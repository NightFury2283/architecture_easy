"""ЛР2: Neo4j находит назначения, PostgreSQL возвращает описание."""
from contextlib import closing

import psycopg2
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from psycopg2.extras import RealDictCursor

import config


class InconsistentDataError(Exception):
    """Обязательные сведения графа и PostgreSQL не согласованы."""


STORE_ERRORS = (InconsistentDataError, psycopg2.Error, DriverError, Neo4jError)
_neo4j = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
COURSES_SQL = """
SELECT c.id::text AS course_id, c.name AS course_name, c.semester, c.total_hours, c.is_elective,
       sp.id::text AS specialty_id, sp.name AS specialty_name, sp.code AS specialty_code,
       sp.degree_level, sp.duration_years AS specialty_duration_years
FROM lecture_course c
JOIN specialty sp ON sp.id = c.specialty_id
WHERE c.id = ANY(%(ids)s::uuid[])
ORDER BY c.name, c.id
"""

LECTURES_SQL = """
SELECT l.id::text AS lecture_id, l.course_id::text AS course_id, l.title, l.annotation,
       l.lecture_type, l.order_number, l.requires_equipment,
       l.department_id::text AS department_id, d.name AS department_name,
       i.name AS institute_name, u.name AS university_name
FROM lecture l
JOIN department d ON d.id=l.department_id
JOIN institute i ON i.id=d.institute_id
JOIN university u ON u.id=i.university_id
WHERE l.id = ANY(%(ids)s::uuid[])
ORDER BY l.course_id, l.order_number, l.id
"""

GROUPS_SQL = """
SELECT id::text AS group_id, name AS group_name, enrollment_year, specialty_id::text AS specialty_id
FROM student_group
WHERE id = ANY(%(ids)s::uuid[])
ORDER BY name, id
"""

AUDIENCE_CYPHER = """
MATCH (g:StudentGroup {enrollment_year:$year})<-[:MEMBER_OF]-(st:Student)-[r:SCHEDULED]->(l:Lecture)
      <-[:HAS_LECTURE]-(c:Course {semester:$semester})
WHERE l.requires_equipment
MATCH (g)-[:BELONGS_TO]->(gd:Department), (c)-[:BELONGS_TO]->(cd:Department)
RETURN l.pg_id AS lecture_id, c.pg_id AS course_id, g.pg_id AS group_id,
       l.type = 'Лекция' AND gd = cd AS is_special, r.schedule_id AS schedule_id,
       collect(DISTINCT st.pg_id) AS student_ids
"""


def _pg_query(sql: str, params: dict) -> list[dict]:
    with closing(psycopg2.connect(config.PG_DSN, connect_timeout=5)) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def find_courses(ids):
    return _pg_query(COURSES_SQL, {"ids": ids})


def find_lectures(ids):
    return _pg_query(LECTURES_SQL, {"ids": ids})


def find_groups(ids):
    return _pg_query(GROUPS_SQL, {"ids": ids})


def find_audience(semester: int, year: int) -> list[dict]:
    with _neo4j.session() as session:
        return session.run(AUDIENCE_CYPHER, semester=semester, year=year).data()
