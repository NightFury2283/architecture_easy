import logging
from datetime import date

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import OAuth2PasswordBearer

import config
import storage
from schemas import ReportResponse, Step, StudentReport

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("lab1")

app = FastAPI(title="Лабораторная работа №1", version="1.0.0")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def verify_jwt(token: str = Depends(oauth2_scheme)) -> dict:
    """Повторная проверка токена, переданного шлюзом."""
    try:
        return jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Невалидный или просроченный JWT")


def rank_students(schedules: dict, attended: dict) -> list[dict]:
    """Процент = посещённые / запланированные лекции группы за период; худшие первыми."""
    ranking = []
    for group_id, data in schedules.items():
        planned = len(data["schedule_ids"])
        for student_id in data["students"]:
            done = attended.get(student_id, 0)
            ranking.append({"group_id": group_id, "student_id": student_id, "planned": planned,
                            "attended": done, "percent": round(100 * done / planned, 2)})
    ranking.sort(key=lambda r: (r["percent"], -r["planned"], r["student_id"]))
    return ranking


@app.get("/api/v1/labs/lab1/attendance-report", response_model=ReportResponse,
         dependencies=[Depends(verify_jwt)],
         summary="10 студентов с минимальным процентом посещения лекций по термину")
def attendance_report(
        term: str = Query(..., min_length=2, description="Термин или фраза"),
        period_start: date = Query(..., description="Начало периода, YYYY-MM-DD"),
        period_end: date = Query(..., description="Конец периода, YYYY-MM-DD")):
    if period_start > period_end:
        raise HTTPException(status_code=400, detail="period_start не может быть позже period_end")

    steps: list[Step] = []

    def note(store: str, action: str, result: str) -> None:
        steps.append(Step(store=store, action=action, result=result))
        log.info("%s | %s | %s", store, action, result)

    def report(students=()) -> ReportResponse:
        return ReportResponse(term=term, period_start=period_start, period_end=period_end,
                              students=list(students), steps=steps)

    try:
        # 1. Elasticsearch: материалы лекций, содержащие термин
        lecture_ids = storage.search_lecture_ids(term)
        note("Elasticsearch", "match_phrase по lecture_materials.content_text",
             f"найдено занятий с термином: {len(lecture_ids)}")
        if not lecture_ids:
            return report()

        # 2. PostgreSQL: лекция -> курс -> специальность -> группы
        groups = {g["group_id"]: g for g in storage.find_groups(lecture_ids)}
        note("PostgreSQL", "lecture -> lecture_course -> specialty -> student_group",
             f"групп: {len(groups)}")
        if not groups:
            return report()

        # 3. MongoDB: кафедра -> институт -> вуз
        hierarchy = storage.find_hierarchy({g["department_id"] for g in groups.values()})
        note("MongoDB", "organization: кафедра -> институт -> университет",
             f"кафедр найдено: {len(hierarchy)}")

        # 4. Neo4j: группа -> расписание -> лекция -> курс за период + студенты групп
        schedules = storage.find_group_schedules(list(groups), lecture_ids, period_start, period_end)
        note("Neo4j", "StudentGroup -> Schedule -> Lecture <- Course за период, Student -> StudentGroup",
             f"групп: {len(schedules)}, "
             f"занятий: {sum(len(s['schedule_ids']) for s in schedules.values())}, "
             f"студентов: {sum(len(s['students']) for s in schedules.values())}")
        if not schedules:
            return report()

        # 5. PostgreSQL: посещаемость и информация о студентах
        schedule_ids = [sid for s in schedules.values() for sid in s["schedule_ids"]]
        attended = storage.count_attended(schedule_ids, period_start, period_end)
        top = rank_students(schedules, attended)[:config.TOP_N]
        note("PostgreSQL", "attendance по schedule_id, партиции по week_start_date",
             f"студентов с отметками: {len(attended)}, отобрано: {len(top)}, "
             f"проценты: {top[0]['percent']}% … {top[-1]['percent']}%")

        info = storage.load_students([row["student_id"] for row in top])
        note("PostgreSQL", "student JOIN department по id отобранных студентов",
             f"профилей получено: {len(info)}")
    except storage.STORE_ERRORS as exc:
        log.exception("Ошибка хранилища")
        raise HTTPException(status_code=503, detail=f"Хранилище недоступно: {exc}") from exc

    students = []
    for row in top:
        st, group, lessons = info[row["student_id"]], groups[row["group_id"]], schedules[row["group_id"]]
        org = hierarchy.get(st["department_id"], {})
        students.append(StudentReport(
            student_id=st["student_id"], student_card_number=st["student_card_number"],
            last_name=st["last_name"], first_name=st["first_name"], patronymic=st["patronymic"],
            email=st["email"], enrollment_date=st["enrollment_date"],
            group_name=group["group_name"], specialty_name=group["specialty_name"],
            specialty_code=group["specialty_code"], degree_level=group["degree_level"],
            department_name=st["department_name"],
            institute_name=org.get("institute"), university_name=org.get("university"),
            planned_lectures=row["planned"], attended_lectures=row["attended"],
            attendance_percent=row["percent"],
            period_start=period_start, period_end=period_end,
            term=term, term_courses=lessons["courses"], term_lectures=lessons["lectures"]))
    return report(students)
