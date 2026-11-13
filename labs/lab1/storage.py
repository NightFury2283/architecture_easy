"""Доступ к хранилищам: по одной функции на шаг запроса."""
from contextlib import closing
from datetime import date, timedelta
from uuid import UUID

import psycopg2
import redis
from elasticsearch import ApiError, Elasticsearch, TransportError
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from psycopg2.extras import RealDictCursor
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError

import config

class InconsistentDataError(Exception):
    """В хранилищах отсутствуют обязательные или согласованные данные."""


STORE_ERRORS = (InconsistentDataError, ApiError, TransportError, Neo4jError, DriverError,
                PyMongoError, RedisError, psycopg2.Error)

# клиенты создаются один раз и подключаются лениво, при первом запросе
_es = Elasticsearch(config.ES_URL, request_timeout=10)
_neo4j = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
_mongo = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000)
_redis = redis.Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, password=config.REDIS_PASSWORD,
                     decode_responses=True, socket_timeout=3)

GROUPS_SQL = """
SELECT DISTINCT g.id::text AS group_id, g.name AS group_name,
       sp.name AS specialty_name, sp.code AS specialty_code, sp.degree_level,
       d.id::text AS department_id, d.name AS department_name
FROM lecture l
JOIN lecture_course c ON c.id = l.course_id
JOIN student_group g ON g.specialty_id = c.specialty_id
JOIN specialty sp ON sp.id = g.specialty_id
JOIN department d ON d.id = g.department_id
WHERE l.id = ANY(%(lecture_ids)s::uuid[]) AND l.lecture_type = %(lecture_type)s
"""

COURSES_SQL = """
SELECT c.id::text AS course_id, c.name AS course_name, c.semester, COUNT(*) AS lectures_count
FROM lecture l
JOIN lecture_course c ON c.id = l.course_id
WHERE l.id = ANY(%(lecture_ids)s::uuid[]) AND l.lecture_type = %(lecture_type)s
GROUP BY c.id, c.name, c.semester
ORDER BY c.name
"""

# курс по выбору засчитывается только записавшимся на него студентам (ELECTED)
SCHEDULES_CYPHER = """
MATCH (g:StudentGroup)-[:HAS_SCHEDULE]->(sc:Schedule)-[:FOR_LECTURE]->(l:Lecture)<-[:HAS_LECTURE]-(c:Course)
WHERE g.pg_id IN $group_ids AND l.pg_id IN $lecture_ids AND l.type = $lecture_type
  AND sc.date >= $start AND sc.date <= $end
WITH g, c, collect(DISTINCT sc.pg_id) AS schedule_ids, collect(DISTINCT l.pg_id) AS lecture_ids
MATCH (st:Student)-[:MEMBER_OF]->(g)
WHERE NOT c.is_elective OR (st)-[:ELECTED]->(c)
RETURN g.pg_id AS group_id, schedule_ids, lecture_ids,
       collect({id: st.pg_id, card: st.student_card_number}) AS students
"""

ATTENDANCE_SQL = """
SELECT student_id::text AS student_id, COUNT(*) FILTER (WHERE is_present) AS attended
FROM attendance
WHERE schedule_id = ANY(%(schedule_ids)s::uuid[])
  AND week_start_date = ANY(%(weeks)s::date[])
GROUP BY student_id
"""

STUDENTS_SQL = """
SELECT id::text AS id, student_card_number, first_name, last_name, patronymic, email,
       enrollment_date::text AS enrollment_date, group_id::text AS group_id,
       department_id::text AS department_id
FROM student
WHERE student_card_number = ANY(%(cards)s)
"""


def _pg_query(sql: str, params: dict) -> list[dict]:
    with closing(psycopg2.connect(config.PG_DSN)) as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def search_lecture_ids(term: str) -> list[str]:
    """Elasticsearch: поиск слова или фразы (русская морфология) по материалам лекций."""
    res = _es.search(index="lecture_materials", query={"match_phrase": {"content_text": term}},
                     source_includes=["lecture_id"], size=10_000)
    return sorted({hit["_source"]["lecture_id"] for hit in res["hits"]["hits"]})


def find_groups(lecture_ids: list[str]) -> list[dict]:
    """PostgreSQL: группы со специальностью и кафедрой, у которых есть найденные лекции."""
    return _pg_query(GROUPS_SQL, {"lecture_ids": lecture_ids, "lecture_type": config.LECTURE_TYPE})


def find_courses(lecture_ids: list[str]) -> list[dict]:
    """PostgreSQL: курсы и число лекций в них, содержащих термин."""
    return _pg_query(COURSES_SQL, {"lecture_ids": lecture_ids, "lecture_type": config.LECTURE_TYPE})


def find_hierarchy(department_ids: set[str]) -> dict[str, dict]:
    """MongoDB: кафедра -> институт и университет (без вложенных групп и студентов)."""
    projection = {"name": 1, "institutes.name": 1,
                  "institutes.departments._id": 1, "institutes.departments.name": 1}
    universities = _mongo["university"]["organization"].find(
        {"institutes.departments._id": {"$in": list(department_ids)}}, projection)
    return {dep["_id"]: {"institute": inst["name"], "university": univ["name"]}
            for univ in universities
            for inst in univ["institutes"]
            for dep in inst["departments"]
            if dep["_id"] in department_ids}


def find_group_schedules(group_ids: list[str], lecture_ids: list[str],
                         start: date, end: date) -> list[dict]:
    """Neo4j: по каждой группе и курсу занятия за период и студенты, которые должны их посещать."""
    with _neo4j.session() as session:
        records = session.run(SCHEDULES_CYPHER, group_ids=group_ids, lecture_ids=lecture_ids,
                              lecture_type=config.LECTURE_TYPE, start=start, end=end)
        return [record.data() for record in records]


def count_attended(schedule_ids: list[str], start: date, end: date) -> dict[str, int]:
    """PostgreSQL: число посещённых занятий. Список недель даёт partition pruning по week_start_date."""
    first_monday = start - timedelta(days=start.weekday())
    weeks = [first_monday + timedelta(weeks=i) for i in range((end - first_monday).days // 7 + 1)]
    rows = _pg_query(ATTENDANCE_SQL, {"schedule_ids": schedule_ids, "weeks": weeks})
    return {row["student_id"]: row["attended"] for row in rows}


def load_profiles(cards: list[str]) -> tuple[dict[str, dict], int]:
    """Redis: профили по номеру зачётки; промахи дочитываются из PG и кладутся в Redis с TTL."""
    pipe = _redis.pipeline()
    for card in cards:
        pipe.hgetall(f"student:{card}")
    profiles = dict(zip(cards, pipe.execute()))

    missing = [card for card, profile in profiles.items() if not _complete_profile(profile, card)]
    if missing:
        restored = {}
        for row in _pg_query(STUDENTS_SQL, {"cards": missing}):
            profile = {k: v for k, v in row.items() if v is not None}
            card = row["student_card_number"]
            if not _complete_profile(profile, card):
                raise InconsistentDataError("Неполная карточка студента в PostgreSQL")
            restored[card] = profile
        if set(restored) != set(missing):
            raise InconsistentDataError("Студент из графа отсутствует в PostgreSQL")
        pipe = _redis.pipeline()
        for card, profile in restored.items():
            key = f"student:{card}"
            pipe.delete(key)
            pipe.hset(key, mapping=profile)
            pipe.expire(key, config.PROFILE_TTL_SEC)
            profiles[card] = profile
        pipe.execute()
    return profiles, len(missing)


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
