"""ЛР2: PostgreSQL отбирает занятия с оборудованием, Neo4j — их слушателей."""
from contextlib import closing

import psycopg2
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from psycopg2.extras import RealDictCursor
from pymongo import MongoClient
from pymongo.errors import PyMongoError

import config


class InconsistentDataError(Exception):
    """Обязательные сведения графа и PostgreSQL/MongoDB не согласованы."""


STORE_ERRORS = (InconsistentDataError, psycopg2.Error, DriverError, Neo4jError, PyMongoError)
_neo4j = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
_mongo = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000,
                     connectTimeoutMS=3000, socketTimeoutMS=5000)

COURSES_SQL = """
SELECT c.id::text AS course_id, c.name AS course_name, c.semester, c.total_hours, c.is_elective,
       sp.id::text AS specialty_id, sp.name AS specialty_name, sp.code AS specialty_code,
       sp.degree_level, sp.duration_years AS specialty_duration_years
FROM lecture_course c
JOIN specialty sp ON sp.id = c.specialty_id
WHERE c.semester = %(semester)s
  AND EXISTS (SELECT 1 FROM lecture l WHERE l.course_id=c.id AND l.requires_equipment)
  AND EXISTS (SELECT 1 FROM student_group g
              WHERE g.specialty_id=c.specialty_id AND g.enrollment_year=%(enrollment_year)s)
ORDER BY c.name, c.id
"""

LECTURES_SQL = """
SELECT l.id::text AS lecture_id, l.course_id::text AS course_id, l.title, l.annotation,
       l.lecture_type, l.order_number, l.requires_equipment, l.is_special_discipline,
       l.department_id::text AS department_id, d.name AS department_name
FROM lecture l
JOIN department d ON d.id=l.department_id
WHERE l.course_id = ANY(%(course_ids)s::uuid[]) AND l.requires_equipment
ORDER BY l.course_id, l.order_number, l.id
"""

GROUPS_SQL = """
SELECT id::text AS group_id, name AS group_name, enrollment_year, specialty_id::text AS specialty_id
FROM student_group
WHERE specialty_id = ANY(%(specialty_ids)s::uuid[]) AND enrollment_year=%(enrollment_year)s
ORDER BY name, id
"""

# В графе нет requires_equipment и года набора: оба условия уже применены PostgreSQL.
# Сначала сворачивается расписание группы/занятия, затем присоединяются студенты.
AUDIENCE_CYPHER = """
MATCH (g:StudentGroup)-[:HAS_SCHEDULE]->(sc:Schedule)-[:FOR_LECTURE]->(l:Lecture)<-[:HAS_LECTURE]-(c:Course)
WHERE g.pg_id IN $group_ids AND l.pg_id IN $lecture_ids
WITH g, l, c, collect(DISTINCT sc.pg_id) AS schedule_ids
MATCH (st:Student)-[:MEMBER_OF]->(g)
WHERE NOT c.is_elective OR (st)-[:ELECTED]->(c)
RETURN l.pg_id AS lecture_id, c.pg_id AS course_id, g.pg_id AS group_id,
       schedule_ids, collect(DISTINCT st.pg_id) AS student_ids
"""


def _pg_query(sql: str, params: dict) -> list[dict]:
    with closing(psycopg2.connect(config.PG_DSN, connect_timeout=5)) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def find_courses(semester: int, enrollment_year: int) -> list[dict]:
    return _pg_query(COURSES_SQL, {"semester": semester, "enrollment_year": enrollment_year})


def find_lectures(course_ids: list[str]) -> list[dict]:
    return _pg_query(LECTURES_SQL, {"course_ids": course_ids})


def find_groups(specialty_ids: list[str], enrollment_year: int) -> list[dict]:
    return _pg_query(GROUPS_SQL, {"specialty_ids": specialty_ids, "enrollment_year": enrollment_year})


def find_audience(group_ids: list[str], lecture_ids: list[str]) -> list[dict]:
    with _neo4j.session() as session:
        return session.run(AUDIENCE_CYPHER, group_ids=group_ids, lecture_ids=lecture_ids).data()


def find_hierarchy(department_ids: set[str]) -> dict[str, dict]:
    projection = {"name": 1, "institutes.name": 1, "institutes.departments._id": 1}
    universities = _mongo["university"]["organization"].find(
        {"institutes.departments._id": {"$in": list(department_ids)}}, projection)
    return {dep["_id"]: {"institute_name": institute["name"], "university_name": university["name"]}
            for university in universities for institute in university["institutes"]
            for dep in institute["departments"] if dep["_id"] in department_ids}
