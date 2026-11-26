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


def rank_students(blocks: list[dict], attended: dict[str, int]) -> list[dict]:
    """Считает процент посещения и сортирует студентов от худших к лучшим."""

    # blocks (список словарей) данные о группах
    # attended (словарь) - посещения
    students: dict[str, dict] = {}
    for block in blocks:
        for st in block["students"]:
            row = students.setdefault(st["id"], {"student_id": st["id"], "card": st["card"],
                                                 "group_id": block["group_id"], "planned": 0})
            row["planned"] += len(block["schedule_ids"]) # число плановых занятий, не часов
            #+= чтобы точно посчитать все занятия, и не перезаписать
    for row in students.values():
        row["attended"] = attended.get(row["student_id"], 0) #ищем посещения студента
        if not 0 <= row["attended"] <= row["planned"] or row["planned"] == 0:
            raise storage.InconsistentDataError("Расписание и посещения не согласованы")
        row["percent"] = round(100 * row["attended"] / row["planned"], 2) # считаем процент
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
        #ищем по термину в Elastic id лекций с термином
        lecture_ids = storage.search_lecture_ids(term)
        note("Elasticsearch", "match_phrase по lecture_materials.content_text",
             f"занятий с термином: {len(lecture_ids)}")
        if not lecture_ids:
            return report()

        #по найденным ids ищем курсы и в них группы

        # Справочник group_id -> группа, специальность и кафедра.
        #по найденным UUID Postgres опреляет курсы и группы соотв. специальностей
        groups = {g["group_id"]: g for g in storage.find_groups(lecture_ids)}
        note("PostgreSQL", "группы со специальностью и кафедрой; EXISTS подходящей лекции в курсах специальности",
             f"групп-кандидатов: {len(groups)}; только lecture_type = Лекция")
        if not groups:
            return report()

        # получаем группы из Neo4j
        #определить реальные занятия за период и их слушателей
        #Один блок соответствует сочетанию группы и курса.
        #делаем запрос в постгрес полсе неофордж. просто студентов можно получить оттуда или 
        #или сразу из neo4j инфу о студенте и когда он должен посетить эту лекцию.
        #потом фильтруем в аттенденсе через постгрес
        #не должно пересекаться потому что
        #в конце редис

        #неофордж потом постгре по второй
        blocks = storage.find_group_schedules(list(groups), lecture_ids, period_start, period_end)
        schedule_ids = sorted({sid for b in blocks for sid in b["schedule_ids"]})
        period_lecture_ids = sorted({lid for b in blocks for lid in b["lecture_ids"]})
        note("Neo4j", "StudentGroup -> Schedule -> Lecture <- Course за период, студенты групп",
             f"групп: {len({b['group_id'] for b in blocks})}, лекций: {len(period_lecture_ids)}, занятий: {len(schedule_ids)}, "
             f"студентов: {len({st['id'] for b in blocks for st in b['students']})}")
        if not schedule_ids:
            return report()

        #посещённые занятия
        courses = [CourseMatch(**c) for c in storage.find_courses(period_lecture_ids)]
        #фактические посещения
        attended = storage.count_attended(schedule_ids, period_start, period_end)

        #считаем топ студентов по посещениям
        top = rank_students(blocks, attended)[:limit]
        if not top:
            return report(courses)
        note("PostgreSQL", "attendance по schedule_id, партиции по week_start_date",
             f"отобрано студентов: {len(top)}, процент: {top[0]['percent']}% … {top[-1]['percent']}%")

        # для найденных студентов по зачётке ищем фамилии
        profiles, misses = storage.load_profiles([row["card"] for row in top])
        note("Redis", "HGETALL student:{зачётка} одним pipeline",
             f"попаданий: {len(top) - misses}, промахов (дочитано из PG): {misses}")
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
