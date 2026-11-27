import logging
from datetime import date
from fractions import Fraction

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config
import storage
from schemas import CourseMatch, ReportResponse, Step, StudentReport

#логгер
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("lab1")

#приложение
app = FastAPI(title="Лабораторная работа №1", version="1.0.0")
service_bearer = HTTPBearer(auto_error=False)

# повторная защита (Защита в глубину)
def verify_service_token(credentials: HTTPAuthorizationCredentials | None = Depends(service_bearer)) -> dict:
    """Только сервисный RS256 JWT от Gateway с назначением lab1-service."""
    try:
        if credentials is None:
            raise jwt.InvalidTokenError("Отсутствует Bearer")
        claims = jwt.decode(credentials.credentials, config.SERVICE_PUBLIC_KEY,
                            algorithms=["RS256"], issuer="api-gateway", audience="lab1-service",
                            options={"require": ["sub", "iss", "aud", "iat", "exp", "token_type"]})
        if claims["token_type"] != "service" or claims["sub"] != "api-gateway":
            raise jwt.InvalidTokenError("Неверное назначение сервисного токена")
        return claims
    except jwt.InvalidTokenError as exc:
        raise HTTPException(401, "Невалидный или просроченный сервисный JWT",
                            headers={"WWW-Authenticate": "Bearer"}) from exc


def rank_students(blocks: list[dict], present: dict[str, set[str]]) -> list[dict]:
    students = {}
    for block in blocks:
        for st in block["students"]:
            row = students.setdefault(st["id"], {"student_id": st["id"], "card": st["card"],
                                                 "group_id": block["group_id"], "schedules": set()})
            row["schedules"].update(st["planned"])
    for row in students.values():
        planned = row.pop("schedules")
        row["planned"] = len(planned)
        # Считаем отметки только на собственных назначениях студента.
        row["attended"] = len(planned.intersection(present.get(row["student_id"], ())))
        row["percent"] = round(100 * row["attended"] / row["planned"], 2)
    return sorted(students.values(), key=lambda r: (
        Fraction(r["attended"], r["planned"]), -r["planned"], r["student_id"]))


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

        #PostgreSQL

        #посещения каждого студента (студент : лекции которые посетил)
        present = storage.find_present(schedule_ids, period_start, period_end)

        #для каждого студента записываем сколько было занятий, сколько посетил
        #и процент посещений

        #region
    #     [
    # {
    #     "student_id": "student-1",
    #     "card": "23Б1000",
    #     "group_id": "group-1",
    #     "planned": 3,
    #     "attended": 2,
    #     "percent": 66.67,
    # }
    #     ]
    #endregion
        top = rank_students(blocks, present)[:limit]
        note("PostgreSQL", "Группы, названия курсов и фактические посещения из attendance",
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
