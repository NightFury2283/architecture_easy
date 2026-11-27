"""ЛР3: плановые и посещённые часы специальных дисциплин для всех студентов группы."""
import logging
from datetime import date

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config
import storage
from schemas import CourseHours, GroupInfo, ReportResponse, Step, StudentHours

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("lab3")
app = FastAPI(title="Лабораторная работа №3", version="1.0.0")
service_bearer = HTTPBearer(auto_error=False)


def verify_service_token(credentials: HTTPAuthorizationCredentials | None = Depends(service_bearer)) -> dict:
    try:
        if credentials is None:
            raise jwt.InvalidTokenError("Отсутствует Bearer")
        claims = jwt.decode(credentials.credentials, config.SERVICE_PUBLIC_KEY,
                            algorithms=["RS256"], issuer="api-gateway", audience="lab3-service",
                            options={"require": ["sub", "iss", "aud", "iat", "exp", "token_type"]})
        if claims["token_type"] != "service" or claims["sub"] != "api-gateway":
            raise jwt.InvalidTokenError("Неверное назначение сервисного токена")
        return claims
    except jwt.InvalidTokenError as exc:
        raise HTTPException(401, "Невалидный или просроченный сервисный JWT",
                            headers={"WWW-Authenticate": "Bearer"}) from exc


def build_student_hours(student: dict, profile: dict, courses: list[dict],
                        hours: dict[tuple[str, str], tuple[int, int]]) -> StudentHours:
    """Каждый специальный курс присутствует, в том числе невыбранный электив с нулём часов."""
    course_hours = []
    elected = set(student["elected_course_ids"])
    for course in courses:
        course_id = course["course_id"]
        enrolled = not course["is_elective"] or course_id in elected
        planned, actual = hours.get((student["id"], course_id), (0, 0))
        if not 0 <= actual <= planned or (planned and not enrolled):
            raise storage.InconsistentDataError("Расписание и посещения не согласованы")
        course_hours.append(CourseHours(
            course_id=course_id, course_name=course["course_name"], specialty_id=course["specialty_id"],
            semester=course["semester"], total_hours=course["total_hours"],
            is_elective=course["is_elective"], is_enrolled=enrolled,
            planned_lectures=planned, attended_lectures=actual,
            planned_hours=planned * config.ACADEMIC_HOURS_PER_LECTURE,
            attended_hours=actual * config.ACADEMIC_HOURS_PER_LECTURE))
    return StudentHours(
        student_id=student["id"], student_card_number=student["card"],
        first_name=profile["first_name"], last_name=profile["last_name"],
        patronymic=profile.get("patronymic"), email=profile.get("email"),
        enrollment_date=profile.get("enrollment_date"), group_id=profile["group_id"],
        department_id=profile["department_id"], courses=course_hours,
        total_planned_hours=sum(c.planned_hours for c in course_hours),
        total_attended_hours=sum(c.attended_hours for c in course_hours))


@app.get("/api/v1/labs/lab3/group-hours-report", response_model=ReportResponse,
         dependencies=[Depends(verify_service_token)],
         summary="Плановые и посещённые часы специальных дисциплин для студентов группы")
def group_hours_report(
        group_name: str = Query(..., min_length=1, description="Точное название группы", examples=["БСБО-01-23"]),
        period_start: date | None = Query(None, description="Необязательная нижняя граница, включительно"),
        period_end: date | None = Query(None, description="Необязательная верхняя граница, включительно")):
    group_name = group_name.strip()
    if not group_name:
        raise HTTPException(400, "Название группы не может состоять только из пробелов")
    if period_start is not None and period_end is not None and period_start > period_end:
        raise HTTPException(400, "period_start не может быть позже period_end")
    steps: list[Step] = []

    def note(store: str, action: str, result: str) -> None:
        steps.append(Step(store=store, action=action, result=result))
        log.info("%s | %s | %s", store, action, result)

    try:
        #Neo4j

        #получаем группу, курсы, студентов и 
        # количество назначенных и посещённых лекций 
        # по каждому студенту и курсу

        #пример

        #region
#         group = {
#     "group_id": "g1",
#     "group_name": "БСБО-01-23",
#     "department_id": "d1",
#     "specialty_id": "sp1",
#     "student_count": 2,
# }
# courses = [
#     {"course_id": "c1", "course_name": "Базы данных", "is_elective": False},
#     {"course_id": "c2", "course_name": "Машинное обучение", "is_elective": True},
# ]
# students = [
#     {"id": "st1", "card": "23Б1000", "elected_course_ids": ["c2"]},
#     {"id": "st2", "card": "23Б1001", "elected_course_ids": []},
# ]
# hours = {
#     ("st1", "c1"): (8, 5),
#     ("st1", "c2"): (6, 4),
#     ("st2", "c1"): (8, 7),
# }
        #endregion
        plan = storage.find_group_plan(group_name, period_start, period_end)
        if plan is None:
            raise HTTPException(404, "Группа не найдена")
        group, courses, students, hours = plan
        note("Neo4j", "Общая кафедра курса и группы; состав, назначения и отметки за период",
             f"студентов: {len(students)}, специальных курсов: {len(courses)}")
        #redis
        profiles = storage.load_profiles([s["card"] for s in students])
        note("Redis", "Карточки всех студентов группы по зачёткам", f"карточек: {len(profiles)}")
        #mongo db
        hierarchy = storage.find_hierarchy(group["department_id"])
        note("MongoDB", "Институт и университет по кафедре группы", hierarchy["university_name"])

        #составляем финальный отчёт
        rows = []
        for student in students:
            profile = profiles[student["card"]]
            if (profile["id"] != student["id"] or profile["group_id"] != group["group_id"] or
                    profile["department_id"] != group["department_id"]):
                raise storage.InconsistentDataError("Карточка студента не согласована с группой")
            rows.append(build_student_hours(student, profile, courses, hours))
        rows.sort(key=lambda s: (s.last_name, s.first_name, s.patronymic or "", s.student_id))
        note("Lab3", "одна лекция = два академических часа; сборка строк всех студентов и курсов",
             f"студентов: {len(rows)}, плановых часов: {sum(s.total_planned_hours for s in rows)}, "
             f"посещённых часов: {sum(s.total_attended_hours for s in rows)}")
        return ReportResponse(group=GroupInfo(**group, **hierarchy), period_start=period_start,
                              period_end=period_end, academic_hours_per_lecture=config.ACADEMIC_HOURS_PER_LECTURE,
                              students=rows, steps=steps)
    except storage.STORE_ERRORS as exc:
        log.exception("Ошибка или несогласованность хранилища")
        raise HTTPException(503, "Хранилище недоступно или данные не согласованы") from exc


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok", "service": "lab3-service"}
