import logging
from datetime import date

from fastapi import Depends, FastAPI, HTTPException, Query
from service_auth import service_token_verifier

import config
import storage
from schemas import CourseMatch, ReportResponse, Step, StudentReport

#логгер
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("lab1")

#приложение
app = FastAPI(title="Лабораторная работа №1", version="1.0.0")
verify_service_token = service_token_verifier(config.SERVICE_PUBLIC_KEY, "lab1-service")


# сборка всех полученных данных для ответа пользователю
def build_student(row: dict, group: dict, profile: dict) -> StudentReport:
    """Строка отчёта: профиль (Redis), группа/специальность/кафедра и посещаемость (PG)."""
    return StudentReport(
        student_id=row["student_id"], student_card_number=row["card"],
        last_name=profile["last_name"], first_name=profile["first_name"],
        patronymic=profile.get("patronymic"), email=profile.get("email"),
        enrollment_date=profile.get("enrollment_date"),
        group_name=group["group_name"], specialty_name=group["specialty_name"],
        specialty_code=group["specialty_code"], degree_level=group["degree_level"],
        department_name=group["department_name"],
        planned_lectures=row["planned"], attended_lectures=row["attended"],
        attendance_percent=row["percent"])

#1 сюда прилетает запрос от gateway
@app.get("/api/v1/labs/lab1/attendance-report", response_model=ReportResponse,
         dependencies=[Depends(verify_service_token)],
         summary="Студенты с минимальным процентом посещения лекций по термину")
def attendance_report(
        term: str = Query(..., min_length=1, description="Слово или фраза", examples=["Базы данных"]),
        period_start: date = Query(..., description="Начало периода, YYYY-MM-DD", examples=["2025-09-08"]),
        period_end: date = Query(..., description="Конец периода, YYYY-MM-DD", examples=["2025-12-31"]),
        limit: int = Query(10, ge=1, le=100, description="Сколько студентов вернуть")):
    term = term.strip()
    if not term:
        raise HTTPException(400, "Термин не может состоять только из пробелов")
    if period_start > period_end:
        raise HTTPException(status_code=400, detail="period_start не может быть позже period_end")

    steps: list[Step] = []

    #записываем путь запроса
    def note(store: str, action: str, result: str) -> None:
        steps.append(Step(store=store, action=action, result=result))
        log.info("%s | %s | %s", store, action, result)

    #сборка финального json
    def report(courses=(), students=()) -> ReportResponse:
        return ReportResponse(term=term, period_start=period_start, period_end=period_end,
                              matched_lectures=sum(c.lectures_count for c in courses),
                              matched_courses=list(courses), students=list(students), steps=steps)

    try:
        #ищем по термину в Elastic id занятий
        lecture_ids = storage.search_lecture_ids(term)
        note("Elasticsearch", "match_phrase по lecture_materials.content_text",
             f"занятий с термином: {len(lecture_ids)}")
        if not lecture_ids:
            return report()

        #Neo4j
        # Возвращает блоки группа и студентов у которых данная лекция (по термину)

    #region
    # {
    #   "group_id": "group-1",
    #   "course_id": "course-1",
    #   "students": [
    #     {"id": "student-1", "card": "23Б1000", "planned": ["s1", "s2"], "lectures": ["l1", "l2"]},
    #     {"id": "student-2", "card": "23Б1001", "planned": ["s1"], "lectures": ["l1"]}
    #   ]
    # }
    #endregion
        blocks = storage.find_group_schedules(lecture_ids, period_start, period_end)
        listeners = [st for b in blocks for st in b["students"]]
        schedule_ids = sorted({sid for st in listeners for sid in st["planned"]})
        period_lectures = sorted({lid for st in listeners for lid in st["lectures"]})
        note("Neo4j", "SCHEDULED: слушатели и проведения лекций за период",
             f"групп и курсов: {len(blocks)}, проведений: {len(schedule_ids)}")
        if not blocks:
            return report()

        #достаём группы, курсы
        groups = storage.find_groups(sorted({b["group_id"] for b in blocks}))
        courses = [CourseMatch(**c) for c in storage.find_courses(period_lectures)]
        if any(b["group_id"] not in groups for b in blocks) or sum(c.lectures_count for c in courses) != len(period_lectures):
            raise storage.InconsistentDataError("Группы или лекции графа отсутствуют в PostgreSQL")

        # PostgreSQL считает назначения, явки и проценты и применяет limit.
        top = storage.find_present(blocks, period_start, period_end, limit)

        #region
    # | `student_id` | `card` | `group_id` |planned|attended|percent|

    # | `student-2` | `23Б1001` | `group-1` | 4 | 0 | 0.00 |
    # | `student-3` | `23Б1002` | `group-1` | 4 | 2 | 50.00 |
    # | `student-1` | `23Б1000` | `group-1` | 3 | 2 | 66.67 |
    #endregion
        note("PostgreSQL", "Группы, курсы и рейтинг по проценту посещения из attendance",
             f"студентов в рейтинге: {len(top)}")

        #получаем данные студентов
        profiles = storage.load_profiles([row["card"] for row in top])
        note("Redis", "Карточки выбранных студентов по зачётке", f"карточек: {len(profiles)}")
        for row in top:
            profile = profiles[row["card"]]
            if (profile["id"] != row["student_id"] or profile["group_id"] != row["group_id"]):
                raise storage.InconsistentDataError("Проекции студента или группы не согласованы")
    except storage.STORE_ERRORS as exc:
        log.exception("Ошибка хранилища")
        raise HTTPException(503, "Хранилище недоступно или данные не согласованы") from exc

    # собираем информацию
    students = [build_student(row, groups[row["group_id"]],
                              profiles[row["card"]])
                for row in top]
    return report(courses, students)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok", "service": "lab1-service"}
