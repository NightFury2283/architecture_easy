"""ЛР3: PostgreSQL — мастер/посещения, Neo4j — связи, Redis — карточки, MongoDB — иерархия."""
from contextlib import closing
from datetime import date, timedelta
from uuid import UUID

import psycopg2
import redis
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from psycopg2.extras import RealDictCursor
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError

import config


class InconsistentDataError(Exception):
    """Обязательные проекции отсутствуют или расходятся."""


STORE_ERRORS = (InconsistentDataError, psycopg2.Error, DriverError, Neo4jError, RedisError, PyMongoError)
_neo4j = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
_mongo = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000)
_redis = redis.Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, password=config.REDIS_PASSWORD,
                     decode_responses=True, socket_timeout=3)

GROUP_SQL = """
SELECT g.id::text AS group_id, g.name AS group_name, g.enrollment_year, g.curator,
       sp.id::text AS specialty_id, sp.name AS specialty_name, sp.code AS specialty_code,
       sp.degree_level, sp.duration_years, d.id::text AS department_id, d.name AS department_name,
       i.id::text AS institute_id, i.university_id::text AS university_id,
       (SELECT count(*) FROM student st WHERE st.group_id=g.id) AS student_count
FROM student_group g
JOIN specialty sp ON sp.id=g.specialty_id
JOIN department d ON d.id=g.department_id
JOIN institute i ON i.id=d.institute_id
WHERE g.name=%(name)s
"""

COURSES_SQL = """
SELECT c.id::text AS course_id, c.name AS course_name, c.specialty_id::text,
       c.semester, c.total_hours, c.is_elective,
       array_agg(l.id::text ORDER BY l.order_number, l.id) AS lecture_ids
FROM lecture_course c JOIN lecture l ON l.course_id=c.id
WHERE c.specialty_id=%(specialty_id)s::uuid
  AND l.department_id=%(department_id)s::uuid
  AND l.lecture_type=%(lecture_type)s AND l.is_special_discipline
GROUP BY c.id ORDER BY c.name, c.id
"""

STUDENTS_CYPHER = """
MATCH (st:Student)-[:MEMBER_OF]->(g:StudentGroup {pg_id: $group_id})
OPTIONAL MATCH (st)-[:ELECTED]->(c:Course)
WHERE c.pg_id IN $course_ids
RETURN st.pg_id AS id, st.student_card_number AS card,
       collect(DISTINCT c.pg_id) AS elected_course_ids
ORDER BY id
"""

SCHEDULES_CYPHER = """
MATCH (g:StudentGroup {pg_id: $group_id})-[:HAS_SCHEDULE]->(sc:Schedule)
      -[:FOR_LECTURE]->(l:Lecture)<-[:HAS_LECTURE]-(c:Course)
WHERE l.pg_id IN $lecture_ids
  AND ($start IS NULL OR sc.date >= $start)
  AND ($end IS NULL OR sc.date <= $end)
RETURN c.pg_id AS course_id, collect(DISTINCT sc.pg_id) AS schedule_ids,
       collect(DISTINCT toString(sc.date)) AS dates
"""

ATTENDANCE_SQL = """
SELECT a.student_id::text AS student_id, l.course_id::text AS course_id,
       COUNT(DISTINCT a.schedule_id) FILTER (WHERE a.is_present) AS attended
FROM attendance a JOIN schedule sc ON sc.id=a.schedule_id
JOIN lecture l ON l.id=sc.lecture_id
WHERE a.schedule_id=ANY(%(schedule_ids)s::uuid[])
  AND a.student_id=ANY(%(student_ids)s::uuid[])
  AND a.week_start_date=ANY(%(weeks)s::date[])
  AND a.week_start_date=sc.week_start_date
GROUP BY a.student_id, l.course_id
"""

PROFILES_SQL = """
SELECT id::text, student_card_number, first_name, last_name, patronymic, email,
       enrollment_date::text, group_id::text, department_id::text
FROM student WHERE student_card_number=ANY(%(cards)s)
"""


def _pg_query(sql: str, params: dict) -> list[dict]:
    with closing(psycopg2.connect(config.PG_DSN)) as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def find_group(name: str) -> dict | None:
    rows = _pg_query(GROUP_SQL, {"name": name})
    return rows[0] if rows else None


def find_courses(group: dict) -> list[dict]:
    """Все специальные курсы кафедры группы; период не меняет состав каталога."""
    return _pg_query(COURSES_SQL, {"specialty_id": group["specialty_id"],
        "department_id": group["department_id"], "lecture_type": config.LECTURE_TYPE})


def find_group_students(group_id: str, course_ids: list[str]) -> list[dict]:
    """Состав группы и ELECTED читаются независимо от наличия расписания в периоде."""
    with _neo4j.session() as session:
        return session.run(STUDENTS_CYPHER, group_id=group_id, course_ids=course_ids).data()


def find_course_schedules(group_id: str, lecture_ids: list[str],
                          start: date | None, end: date | None) -> list[dict]:
    if not lecture_ids:
        return []
    with _neo4j.session() as session:
        return session.run(SCHEDULES_CYPHER, group_id=group_id, lecture_ids=lecture_ids,
                           start=start, end=end).data()


def count_attended(blocks: list[dict], student_ids: list[str]) -> dict[tuple[str, str], int]:
    schedule_ids = sorted({sid for block in blocks for sid in block["schedule_ids"]})
    if not schedule_ids or not student_ids:
        return {}
    dates = {date.fromisoformat(value) for block in blocks for value in block["dates"]}
    weeks = sorted({value - timedelta(days=value.weekday()) for value in dates})
    rows = _pg_query(ATTENDANCE_SQL, {"schedule_ids": schedule_ids, "student_ids": student_ids, "weeks": weeks})
    return {(row["student_id"], row["course_id"]): row["attended"] for row in rows}


def find_hierarchy(group: dict) -> dict:
    """MongoDB возвращает названия нужного института и вуза без вложенных карточек."""
    projection = {"name": 1, "institutes._id": 1, "institutes.name": 1,
                  "institutes.departments._id": 1}
    documents = _mongo["university"]["organization"].find(
        {"_id": group["university_id"], "institutes.departments._id": group["department_id"]}, projection)
    for university in documents:
        for institute in university["institutes"]:
            if (institute["_id"] == group["institute_id"] and
                    any(d["_id"] == group["department_id"] for d in institute["departments"])):
                return {"university_name": university["name"], "institute_name": institute["name"]}
    raise InconsistentDataError("Иерархия группы отсутствует в MongoDB")


def _complete_profile(profile: dict, card: str) -> bool:
    if (profile.get("student_card_number") != card or
            not profile.get("first_name") or not profile.get("last_name")):
        return False
    try:
        for field in ("id", "group_id", "department_id"):
            UUID(profile[field])
        if profile.get("enrollment_date"):
            date.fromisoformat(profile["enrollment_date"])
    except (KeyError, ValueError, TypeError, AttributeError):
        return False
    return True


def load_profiles(cards: list[str]) -> tuple[dict[str, dict], int]:
    if not cards:
        return {}, 0
    pipe = _redis.pipeline()
    for card in cards:
        pipe.hgetall(f"student:{card}")
    profiles = dict(zip(cards, pipe.execute()))
    missing = [card for card, profile in profiles.items() if not _complete_profile(profile, card)]
    if missing:
        restored = {}
        for row in _pg_query(PROFILES_SQL, {"cards": missing}):
            profile = {k: v for k, v in row.items() if v is not None}
            card = row["student_card_number"]
            if not _complete_profile(profile, card):
                raise InconsistentDataError("Неполная карточка студента в PostgreSQL")
            restored[card] = profile
        if set(restored) != set(missing):
            raise InconsistentDataError("Студент графа отсутствует в PostgreSQL")
        pipe = _redis.pipeline()
        for card, profile in restored.items():
            key = f"student:{card}"
            pipe.delete(key)
            pipe.hset(key, mapping=profile)
            pipe.expire(key, config.PROFILE_TTL_SEC)
            profiles[card] = profile
        pipe.execute()
    return profiles, len(missing)
