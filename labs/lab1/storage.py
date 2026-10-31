"""Доступ к хранилищам: по одной функции на шаг запроса."""
from contextlib import closing
from datetime import date, timedelta

import psycopg2
from elasticsearch import Elasticsearch
from elasticsearch.exceptions import ElasticsearchException
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from psycopg2.extras import RealDictCursor
from pymongo import MongoClient
from pymongo.errors import PyMongoError

import config

STORE_ERRORS = (ElasticsearchException, Neo4jError, DriverError, PyMongoError, psycopg2.Error)

# клиенты подключаются лениво, при первом запросе
_es = Elasticsearch(config.ES_URL, timeout=10)
_neo4j = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
_mongo = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000)

# группы идут от лекции через курс и специальность, студенты не затрагиваются
GROUPS_SQL = """
SELECT g.id::text AS group_id, g.name AS group_name,
       sp.name AS specialty_name, sp.code AS specialty_code, sp.degree_level,
       ds.department_id::text AS department_id
FROM student_group g
JOIN specialty sp ON sp.id = g.specialty_id
JOIN department_specialty ds ON ds.specialty_id = sp.id AND ds.is_primary
WHERE g.specialty_id IN (
    SELECT c.specialty_id
    FROM lecture l
    JOIN lecture_course c ON c.id = l.course_id
    WHERE l.id = ANY(%(lecture_ids)s::uuid[]) AND l.lecture_type = %(lecture_type)s)
ORDER BY g.name
"""

ATTENDANCE_SQL = """
SELECT student_id::text AS student_id, COUNT(*) FILTER (WHERE is_present) AS attended
FROM attendance
WHERE schedule_id = ANY(%(schedule_ids)s::uuid[])
  AND week_start_date = ANY(%(weeks)s::date[])
GROUP BY student_id
"""

STUDENTS_SQL = """
SELECT s.id::text AS student_id, s.student_card_number, s.last_name, s.first_name,
       s.patronymic, s.email, s.enrollment_date, s.department_id::text AS department_id,
       d.name AS department_name
FROM student s
JOIN department d ON d.id = s.department_id
WHERE s.id = ANY(%(student_ids)s::uuid[])
"""

SCHEDULES_CYPHER = """
MATCH (g:StudentGroup)-[:HAS_SCHEDULE]->(sc:Schedule)-[:FOR_LECTURE]->(l:Lecture)<-[:HAS_LECTURE]-(c:Course)
WHERE g.pg_id IN $group_ids AND l.pg_id IN $lecture_ids AND l.type = $lecture_type
  AND sc.date >= $start AND sc.date <= $end
WITH g, collect(sc.pg_id) AS schedule_ids, collect(DISTINCT c.name) AS courses,
     collect(DISTINCT l.title) AS lectures
MATCH (st:Student)-[:MEMBER_OF]->(g)
RETURN g.pg_id AS group_id, schedule_ids, courses, lectures, collect(st.pg_id) AS students
"""


def _pg_query(sql: str, params: dict) -> list[dict]:
    with closing(psycopg2.connect(config.PG_DSN)) as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def search_lecture_ids(term: str) -> list[str]:
    """Elasticsearch: полнотекстовый поиск слова/фразы (русская морфология) по материалам лекций."""
    res = _es.search(index="lecture_materials", body={
        "query": {"match_phrase": {"content_text": term}},
        "_source": ["lecture_id"], "size": 10_000})
    return sorted({hit["_source"]["lecture_id"] for hit in res["hits"]["hits"]})


def find_groups(lecture_ids: list[str]) -> list[dict]:
    """PostgreSQL: группы специальностей, у которых есть найденные лекции (тип «Лекция»)."""
    return _pg_query(GROUPS_SQL, {"lecture_ids": lecture_ids, "lecture_type": config.LECTURE_TYPE})


def find_hierarchy(department_ids: set[str]) -> dict[str, dict]:
    """MongoDB: кафедра -> институт -> университет (вложенные группы и студенты не читаются)."""
    projection = {"name": 1, "institutes._id": 1, "institutes.name": 1,
                  "institutes.departments._id": 1, "institutes.departments.name": 1}
    universities = _mongo["university"]["organization"].find(
        {"institutes.departments._id": {"$in": list(department_ids)}}, projection)
    return {dep["_id"]: {"institute": inst["name"], "university": univ["name"]}
            for univ in universities
            for inst in univ["institutes"]
            for dep in inst["departments"]
            if dep["_id"] in department_ids}


def find_group_schedules(group_ids: list[str], lecture_ids: list[str],
                         start: date, end: date) -> dict[str, dict]:
    """Neo4j: по каждой группе её занятия за период, курсы и лекции с термином, студенты группы."""
    with _neo4j.session() as session:
        records = session.run(SCHEDULES_CYPHER, group_ids=group_ids, lecture_ids=lecture_ids,
                              lecture_type=config.LECTURE_TYPE, start=start, end=end)
        return {r["group_id"]: {"schedule_ids": r["schedule_ids"], "courses": sorted(r["courses"]),
                                "lectures": sorted(r["lectures"]), "students": r["students"]}
                for r in records}


def count_attended(schedule_ids: list[str], start: date, end: date) -> dict[str, int]:
    """PostgreSQL: число посещённых занятий. Список недель даёт partition pruning по week_start_date."""
    first_monday = start - timedelta(days=start.weekday())
    weeks = [first_monday + timedelta(weeks=i) for i in range((end - first_monday).days // 7 + 1)]
    rows = _pg_query(ATTENDANCE_SQL, {"schedule_ids": schedule_ids, "weeks": weeks})
    return {row["student_id"]: row["attended"] for row in rows}


def load_students(student_ids: list[str]) -> dict[str, dict]:
    """PostgreSQL: полная информация о студентах, попавших в отчёт."""
    return {row["student_id"]: row for row in _pg_query(STUDENTS_SQL, {"student_ids": student_ids})}
