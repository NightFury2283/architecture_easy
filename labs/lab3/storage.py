"""ЛР3: Neo4j — план и посещения, Redis — карточки, MongoDB — иерархия."""
from datetime import date
from uuid import UUID

import redis
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError

import config


class InconsistentDataError(Exception):
    """Обязательные проекции отсутствуют или расходятся."""


STORE_ERRORS = (InconsistentDataError, DriverError, Neo4jError, RedisError, PyMongoError)
_neo4j = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
_mongo = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000)
_redis = redis.Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, password=config.REDIS_PASSWORD,
                     decode_responses=True, socket_timeout=3)

GROUP_CYPHER = """
MATCH (g:StudentGroup {name:$name})-[:STUDIES]->(sp:Specialty), (g)-[:BELONGS_TO]->(d:Department)
RETURN g.pg_id AS group_id, g.name AS group_name, g.enrollment_year AS enrollment_year,
       g.curator AS curator, d.pg_id AS department_id, d.name AS department_name,
       sp.pg_id AS specialty_id, sp.name AS specialty_name, sp.code AS specialty_code,
       sp.degree_level AS degree_level, sp.duration_years AS duration_years
"""

COURSES_CYPHER = """
MATCH (g:StudentGroup {pg_id:$group_id})-[:BELONGS_TO]->(d:Department)<-[:BELONGS_TO]-(c:Course)
MATCH (g)-[:STUDIES]->(sp:Specialty)-[:HAS_COURSE]->(c)
WHERE EXISTS { MATCH (c)-[:HAS_LECTURE]->(:Lecture {type:$lecture_type}) }
RETURN c.pg_id AS course_id, c.name AS course_name, sp.pg_id AS specialty_id,
       c.semester AS semester, c.total_hours AS total_hours, c.is_elective AS is_elective
ORDER BY course_name, course_id
"""

STUDENTS_CYPHER = """
MATCH (st:Student)-[:MEMBER_OF]->(:StudentGroup {pg_id:$group_id})
OPTIONAL MATCH (st)-[:ELECTED]->(c:Course)
RETURN st.pg_id AS id, st.student_card_number AS card, collect(c.pg_id) AS elected_course_ids
"""

HOURS_CYPHER = """
MATCH (:StudentGroup {pg_id:$group_id})<-[:MEMBER_OF]-(st:Student)-[r:SCHEDULED]->(l:Lecture)
      <-[:HAS_LECTURE]-(c:Course)
WHERE c.pg_id IN $course_ids AND l.type=$lecture_type
  AND ($start IS NULL OR r.date >= $start) AND ($end IS NULL OR r.date <= $end)
RETURN st.pg_id AS student_id, c.pg_id AS course_id, count(r) AS planned,
       sum(CASE WHEN r.is_present THEN 1 ELSE 0 END) AS attended
"""


def find_group_plan(name, start, end):
    with _neo4j.session() as session:
        group_record = session.run(GROUP_CYPHER, name=name).single()
        if group_record is None:
            return None
        group = group_record.data()
        gid = group["group_id"]
        courses = session.run(COURSES_CYPHER, group_id=gid, lecture_type=config.LECTURE_TYPE).data()
        students = session.run(STUDENTS_CYPHER, group_id=gid).data()
        counts = session.run(HOURS_CYPHER, group_id=gid, course_ids=[c["course_id"] for c in courses],
                             lecture_type=config.LECTURE_TYPE, start=start, end=end)
        hours = {(r["student_id"], r["course_id"]): (r["planned"], r["attended"]) for r in counts}
    group["student_count"] = len(students)
    return group, courses, students, hours


def find_hierarchy(department_id: str) -> dict:
    projection = {"name": 1, "institutes._id": 1, "institutes.name": 1, "institutes.departments._id": 1}
    university = _mongo["university"]["organization"].find_one(
        {"institutes.departments._id": department_id}, projection)
    if university:
        for institute in university["institutes"]:
            if any(d["_id"] == department_id for d in institute["departments"]):
                return {"university_name": university["name"], "university_id": university["_id"],
                        "institute_name": institute["name"], "institute_id": institute["_id"]}
    raise InconsistentDataError("Кафедра группы отсутствует в MongoDB")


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
