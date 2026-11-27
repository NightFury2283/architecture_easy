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
    """Охват — объединение слушателей, вместимость — максимум одного проведения."""
    lectures: dict[str, dict] = {}
    for block in blocks:
        row = lectures.setdefault(block["lecture_id"], {
            "course_id": block["course_id"], "student_ids": set(), "schedule_ids": set(), "groups": {}, "capacity": 0})
        if row["course_id"] != block["course_id"]:
            raise storage.InconsistentDataError("Занятие связано с несколькими курсами")
        group = row["groups"].setdefault(block["group_id"], {"student_ids": set(), "schedule_ids": set(),
                                                         "is_special_discipline": block["is_special"]})
        row["capacity"] = max(row["capacity"], len(block["student_ids"]))
        group["student_ids"].update(block["student_ids"])
        group["schedule_ids"].add(block["schedule_id"])
        row["student_ids"].update(block["student_ids"])
        row["schedule_ids"].add(block["schedule_id"])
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
        #ищет лекции требующие оборудования - lecture.requires_equipment

        #ищем по заданному семестру и году слушателей

        #пример

    #region
    #         [
    #     {
    #         "lecture_id": "l1",
    #         "course_id": "c1",
    #         "group_id": "g1",
    #         "schedule_id": "s1",
    #         "student_ids": ["st1", "st2"],
    #         "is_special": True,
    #     },
    #     {
    #         "lecture_id": "l1",
    #         "course_id": "c1",
    #         "group_id": "g2",
    #         "schedule_id": "s2",
    #         "student_ids": ["st3", "st4", "st5"],
    #         "is_special": True,
    #     },
    # ]
    #endregion
        blocks = storage.find_audience(semester, enrollment_year)
        #объединяем группы по теме лекции и считаем объём аудитории
        audience = summarize_audience(blocks)
        note("Neo4j", "Назначения по семестру, году набора и оборудованию",
             f"проведений: {len(blocks)}, занятий программы: {len(audience)}")
        if not audience:
            return report()

        course_ids = {b["course_id"] for b in blocks}
        group_ids = {b["group_id"] for b in blocks}

        #собираем Список с названием курса, семестром и данными специальности
        courses = storage.find_courses(sorted(course_ids))

        #Список с темой, типом занятия, оборудованием и названиями кафедры, института и вуза
        lectures = storage.find_lectures(sorted(audience))
        #Список с названиями групп и годом набора
        group_by_id = {g["group_id"]: g for g in storage.find_groups(sorted(group_ids))}

        #сверяем полученные данные между PostgreSQL и Neo4j
        if ({c["course_id"] for c in courses} != course_ids or set(group_by_id) != group_ids or
                {l["lecture_id"] for l in lectures} != set(audience) or
                any(l["course_id"] != audience[l["lecture_id"]]["course_id"] for l in lectures)):
            raise storage.InconsistentDataError("Справочники PostgreSQL расходятся с назначениями")
        note("PostgreSQL", "Описание выбранных курсов, занятий, групп, кафедр и вузов",
             f"курсов: {len(courses)}, групп: {len(group_by_id)}")

        result = []
        for course in courses:
            lecture_reports = []
            course_students: set[str] = set()
            for lecture in lectures:
                if lecture["course_id"] != course["course_id"] or lecture["lecture_id"] not in audience:
                    continue
                stats = audience[lecture["lecture_id"]]
                #region
    #             [
    # {"group_id": "g1", "group_name": "БСБО-01-23", "enrollment_year": 2023,
    #  "listeners_count": 2, "scheduled_classes_count": 2, "is_special_discipline": True},
    # {"group_id": "g2", "group_name": "БСБО-02-23", "enrollment_year": 2023,
    #  "listeners_count": 3, "scheduled_classes_count": 1, "is_special_discipline": True},
    #             ]
    #endregion
                group_reports = [GroupAudience(
                    group_id=gid, group_name=group_by_id[gid]["group_name"],
                    enrollment_year=group_by_id[gid]["enrollment_year"],
                    listeners_count=len(group["student_ids"]), is_special_discipline=group["is_special_discipline"],
                    scheduled_classes_count=len(group["schedule_ids"]))
                    for gid, group in stats["groups"].items()]
                group_reports.sort(key=lambda g: (g.group_name, g.group_id))
                flags = {g.is_special_discipline for g in group_reports}
                lecture_reports.append(LectureAudience(
                    is_special_discipline=flags.pop() if len(flags) == 1 else None,
                    **lecture, scheduled_classes_count=len(stats["schedule_ids"]),
                    total_listeners_count=len(stats["student_ids"]),
                    required_room_capacity=stats["capacity"],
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
