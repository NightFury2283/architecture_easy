"""Доступ к хранилищам: по одной функции на шаг запроса."""
from contextlib import closing
from datetime import date, timedelta
from uuid import UUID

import psycopg2
import redis
from elasticsearch import ApiError, Elasticsearch, TransportError
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from psycopg2.extras import Json, RealDictCursor
from redis.exceptions import RedisError

import config

class InconsistentDataError(Exception):
    """В хранилищах отсутствуют обязательные или согласованные данные."""


STORE_ERRORS = (InconsistentDataError, ApiError, TransportError, Neo4jError, DriverError,
                RedisError, psycopg2.Error)

# клиенты создаются один раз и подключаются лениво, при первом запросе
_es = Elasticsearch(config.ES_URL, request_timeout=10)
_neo4j = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
_redis = redis.Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, password=config.REDIS_PASSWORD,
                     decode_responses=True, socket_timeout=3)

GROUPS_SQL = """
SELECT g.id::text AS group_id, g.name AS group_name,
       sp.name AS specialty_name, sp.code AS specialty_code, sp.degree_level,
       d.id::text AS department_id, d.name AS department_name
FROM student_group g
JOIN specialty sp ON sp.id = g.specialty_id
JOIN department d ON d.id = g.department_id
WHERE g.id = ANY(%(group_ids)s::uuid[])
"""

COURSES_SQL = """
SELECT c.id::text AS course_id, c.name AS course_name, c.semester, COUNT(*) AS lectures_count
FROM lecture l
JOIN lecture_course c ON c.id = l.course_id
WHERE l.id = ANY(%(lecture_ids)s::uuid[]) AND l.lecture_type = %(lecture_type)s
GROUP BY c.id, c.name, c.semester
ORDER BY c.name
"""

SCHEDULES_CYPHER = """
MATCH (g:StudentGroup)<-[:MEMBER_OF]-(st:Student)-[r:SCHEDULED]->(l:Lecture)<-[:HAS_LECTURE]-(c:Course)
WHERE l.pg_id IN $lecture_ids AND l.type = $lecture_type AND $start <= r.date <= $end
WITH g, c, st, collect(DISTINCT r.schedule_id) AS planned, collect(DISTINCT l.pg_id) AS lectures
RETURN g.pg_id AS group_id, c.pg_id AS course_id,
       collect({id:st.pg_id, card:st.student_card_number, planned:planned, lectures:lectures}) AS students
"""

ATTENDANCE_SQL = """
WITH totals AS (
    SELECT p.student_id, p.card, p.group_id,
           COUNT(DISTINCT s.schedule_id) AS planned,
           COUNT(DISTINCT a.schedule_id) AS attended
    FROM jsonb_to_recordset(%(assignments)s::jsonb) 
         AS p(student_id uuid, card text, group_id uuid, schedule_ids uuid[])
    CROSS JOIN LATERAL unnest(p.schedule_ids) AS s(schedule_id)
    LEFT JOIN attendance a
           ON a.student_id = p.student_id AND a.schedule_id = s.schedule_id
          AND a.is_present
          AND a.week_start_date BETWEEN %(first_week)s AND %(last_week)s
    GROUP BY p.student_id, p.card, p.group_id
)
SELECT student_id::text, card, group_id::text, planned, attended,
       ROUND(100.0 * attended / planned, 2) AS percent
FROM totals
ORDER BY attended::numeric / planned, planned DESC, student_id
LIMIT %(limit)s
"""


#jsonb_to_recordset() превращает каждый объект входного JSON
#  в строку, с которой можно работать в SQL.

def _pg_query(sql: str, params: dict) -> list[dict]:
    with closing(psycopg2.connect(config.PG_DSN)) as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def search_lecture_ids(term: str) -> list[str]:
    """Elasticsearch: поиск слова или фразы (русская морфология) по материалам лекций."""
    res = _es.search(index="lecture_materials", query={"match_phrase": {"content_text": term}},
                     source_includes=["lecture_id"], size=10_000)
    return sorted({hit["_source"]["lecture_id"] for hit in res["hits"]["hits"]})


def find_groups(group_ids: list[str]) -> dict[str, dict]:
    return {g["group_id"]: g for g in _pg_query(GROUPS_SQL, {"group_ids": group_ids})}


def find_courses(lecture_ids: list[str]) -> list[dict]:
    """PostgreSQL: курсы и число лекций в них, содержащих термин."""
    return _pg_query(COURSES_SQL, {"lecture_ids": lecture_ids, "lecture_type": config.LECTURE_TYPE})

def find_group_schedules(lecture_ids: list[str],
                         start: date, end: date) -> list[dict]:
    """Neo4j: по каждой группе и курсу занятия за период и студенты, которые должны их посещать."""
    with _neo4j.session() as session:
        records = session.run(SCHEDULES_CYPHER, lecture_ids=lecture_ids,
                              lecture_type=config.LECTURE_TYPE, start=start, end=end)
        return [record.data() for record in records]


def find_present(blocks: list[dict], start: date, end: date, limit: int = 10) -> list[dict]:
    """PostgreSQL: сопоставляет назначения с явками и возвращает рейтинг с лимитом."""
    assignments = [
        {"student_id": student["id"], "card": student["card"],
         "group_id": block["group_id"], "schedule_ids": student["planned"]}
        for block in blocks for student in block["students"]
    ]
    return _pg_query(ATTENDANCE_SQL, {
        "assignments": Json(assignments),
        "first_week": start - timedelta(days=start.weekday()),
        "last_week": end - timedelta(days=end.weekday()),
        "limit": limit,
    })


def load_profiles(cards: list[str]) -> dict[str, dict]:
    pipe = _redis.pipeline()
    for card in cards:
        pipe.hgetall(f"student:{card}")
    profiles = dict(zip(cards, pipe.execute()))
    if any(not _complete_profile(profile, card) for card, profile in profiles.items()):
        raise InconsistentDataError("В Redis отсутствует полная карточка студента")
    return profiles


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
