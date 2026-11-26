"""ЛР2: аудитории для назначенных занятий, требующих технических средств."""
import logging

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config
import storage
from schemas import CourseAudience, GroupAudience, LectureAudience, ReportResponse, Step

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("lab2")
app = FastAPI(title="Лабораторная работа №2", version="1.0.0")
service_bearer = HTTPBearer(auto_error=False)


def verify_service_token(credentials: HTTPAuthorizationCredentials | None = Depends(service_bearer)) -> dict:
    try:
        if credentials is None:
            raise jwt.InvalidTokenError("Отсутствует Bearer")
        claims = jwt.decode(credentials.credentials, config.SERVICE_PUBLIC_KEY,
                            algorithms=["RS256"], issuer="api-gateway", audience="lab2-service",
                            options={"require": ["sub", "iss", "aud", "iat", "exp", "token_type"]})
        if claims["token_type"] != "service" or claims["sub"] != "api-gateway":
            raise jwt.InvalidTokenError("Неверное назначение сервисного токена")
        return claims
    except jwt.InvalidTokenError as exc:
        raise HTTPException(401, "Невалидный или просроченный сервисный JWT",
                            headers={"WWW-Authenticate": "Bearer"}) from exc


def summarize_audience(blocks: list[dict]) -> dict[str, dict]:
    """Повторы расписания не умножают слушателей.

    В текущей модели одно Schedule принадлежит одной группе, а MEMBER_OF/ELECTED
    не имеют интервалов действия. Поэтому eligible-состав группы одинаков
    на повторениях этой лекции: максимум по группе равен максимуму по Schedule.
    """
    lectures: dict[str, dict] = {}
    for block in blocks:
        if not block["student_ids"] or not block["schedule_ids"]:
            continue
        row = lectures.setdefault(block["lecture_id"], {
            "course_id": block["course_id"], "student_ids": set(), "schedule_ids": set(), "groups": {}})
        if row["course_id"] != block["course_id"]:
            raise storage.InconsistentDataError("Занятие связано с несколькими курсами")
        group = row["groups"].setdefault(block["group_id"], {"student_ids": set(), "schedule_ids": set()})
        group["student_ids"].update(block["student_ids"])
        group["schedule_ids"].update(block["schedule_ids"])
        row["student_ids"].update(block["student_ids"])
        row["schedule_ids"].update(block["schedule_ids"])
    return lectures

# 1. Сюда прилетает запрос от Gateway
@app.get("/api/v1/labs/lab2/classroom-capacity", response_model=ReportResponse,
         dependencies=[Depends(verify_service_token)],
         summary="Вместимость аудиторий для занятий с техническими средствами")
def classroom_capacity(
        semester: int = Query(..., ge=1, le=12, description="Семестр курса", examples=[5]),
        enrollment_year: int = Query(..., ge=1900, le=2100,
                                     description="Год набора групп", examples=[2023])):
    steps: list[Step] = []

    def note(store: str, action: str, result: str) -> None:
        steps.append(Step(store=store, action=action, result=result))
        log.info("%s | %s | %s", store, action, result)

    def report(courses=()) -> ReportResponse:
        return ReportResponse(semester=semester, enrollment_year=enrollment_year,
                              courses=list(courses), steps=steps)

    try:
        courses = storage.find_courses(semester, enrollment_year)
        lectures = storage.find_lectures([course["course_id"] for course in courses]) if courses else []
        groups = storage.find_groups(sorted({c["specialty_id"] for c in courses}), enrollment_year) if courses else []
        note("PostgreSQL", "семестр курса, год набора; lecture.requires_equipment = true",
             f"курсов-кандидатов: {len(courses)}, занятий: {len(lectures)}, групп: {len(groups)}")
        if not courses or not lectures or not groups:
            return report()

        course_by_id = {course["course_id"]: course for course in courses}
        lecture_by_id = {lecture["lecture_id"]: lecture for lecture in lectures}
        group_by_id = {group["group_id"]: group for group in groups}
        blocks = storage.find_audience(list(group_by_id), list(lecture_by_id))
        for block in blocks:
            lecture = lecture_by_id.get(block["lecture_id"])
            group = group_by_id.get(block["group_id"])
            if (lecture is None or group is None or lecture["course_id"] != block["course_id"] or
                    group["specialty_id"] != course_by_id[lecture["course_id"]]["specialty_id"]):
                raise storage.InconsistentDataError("Учебные связи Neo4j не согласованы с PostgreSQL")
        audience = summarize_audience(blocks)
        note("Neo4j", "StudentGroup -> Schedule -> Lecture <- Course; MEMBER_OF, ELECTED",
             f"назначенных занятий программы: {len(audience)}, "
             f"проведений: {len({s for row in audience.values() for s in row['schedule_ids']})}, "
             f"уникальных слушателей: {len({s for row in audience.values() for s in row['student_ids']})}")
        if not audience:
            return report()

        hierarchy = storage.find_hierarchy({lecture_by_id[lid]["department_id"] for lid in audience})
        note("MongoDB", "кафедра занятия -> институт -> университет (find + projection)",
             f"кафедр найдено: {len(hierarchy)}")

        result = []
        for course in courses:
            lecture_reports = []
            course_students: set[str] = set()
            for lecture in lectures:
                if lecture["course_id"] != course["course_id"] or lecture["lecture_id"] not in audience:
                    continue
                stats = audience[lecture["lecture_id"]]
                org = hierarchy.get(lecture["department_id"])
                if org is None:
                    raise storage.InconsistentDataError("Кафедра занятия отсутствует в MongoDB")
                group_reports = [GroupAudience(
                    group_id=gid, group_name=group_by_id[gid]["group_name"],
                    enrollment_year=group_by_id[gid]["enrollment_year"],
                    listeners_count=len(group["student_ids"]),
                    scheduled_classes_count=len(group["schedule_ids"]))
                    for gid, group in stats["groups"].items()]
                group_reports.sort(key=lambda g: (g.group_name, g.group_id))
                lecture_reports.append(LectureAudience(
                    **lecture, **org, scheduled_classes_count=len(stats["schedule_ids"]),
                    total_listeners_count=len(stats["student_ids"]),
                    required_room_capacity=max(g.listeners_count for g in group_reports),
                    groups=group_reports))
                course_students.update(stats["student_ids"])
            if lecture_reports:
                result.append(CourseAudience(
                    **course, total_enrolled_students=len(course_students),
                    required_room_capacity=max(l.required_room_capacity for l in lecture_reports),
                    lectures=lecture_reports))
        note("Python", "уникальные слушатели; вместимость = максимум состава отдельного проведения",
             f"курсов в отчёте: {len(result)}, занятий: {sum(len(c.lectures) for c in result)}")
        return report(result)
    except storage.STORE_ERRORS as exc:
        log.exception("Ошибка хранилища или несогласованные данные")
        raise HTTPException(503, "Хранилище недоступно или данные не согласованы") from exc


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok", "service": "lab2-service"}
