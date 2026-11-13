"""Независимый SQL-эталон против реальных HTTP-ответов; выполняется в Lab1."""
import importlib.metadata
import json
import os
import sys
from datetime import date
from pathlib import Path

import main
import storage

request = json.load(sys.stdin)
mode = request.get("mode", "verify")
r = storage._redis

if mode == "cache":
    card = request["card"]
    assert card.startswith("23Б"), "Only generated student cards can be tested"
    key = f"student:{card}"
    if request["action"] == "snapshot":
        result = {"profile": r.hgetall(key), "ttl": r.ttl(key)}
    elif request["action"] == "partial":
        r.hdel(key, "first_name")
        result = {"ok": True}
    elif request["action"] == "missing":
        r.delete(key)
        result = {"ok": True}
    elif request["action"] == "wrong_identity":
        r.hset(key, "id", "00000000-0000-4000-8000-000000000000")
        result = {"ok": True}
    elif request["action"] == "inspect":
        result = {"complete": storage._complete_profile(r.hgetall(key), card), "ttl": r.ttl(key)}
    elif request["action"] == "restore":
        saved = request["snapshot"]
        pipe = r.pipeline()
        pipe.delete(key)
        if saved["profile"]:
            pipe.hset(key, mapping=saved["profile"])
            if saved["ttl"] > 0:
                pipe.expire(key, saved["ttl"])
        pipe.execute()
        result = {"ok": True}
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0)

assert not {"JWT_SECRET", "ANALYTICS_PASSWORD", "SERVICE_PRIVATE_KEY_FILE"} & set(os.environ)
assert not Path("/run/secrets/service_private_key").exists()

ELIGIBLE = """
FROM student st
JOIN student_group g ON g.id = st.group_id
JOIN lecture_course c ON c.specialty_id = g.specialty_id
JOIN lecture l ON l.course_id = c.id
JOIN schedule sc ON sc.lecture_id = l.id AND sc.group_id = g.id
WHERE l.id = ANY(%(ids)s::uuid[]) AND l.lecture_type = 'Лекция'
  AND sc.scheduled_date BETWEEN %(start)s::date AND %(end)s::date
  AND (NOT c.is_elective OR EXISTS (
      SELECT 1 FROM student_course ec WHERE ec.student_id = st.id AND ec.course_id = c.id))
"""
ORACLE = """
WITH eligible AS (SELECT st.id AS student_id, sc.id AS schedule_id, sc.week_start_date """ + ELIGIBLE + """),
stats AS (
 SELECT e.student_id, COUNT(*) AS planned_lectures,
        COUNT(*) FILTER (WHERE a.is_present) AS attended_lectures
 FROM eligible e LEFT JOIN attendance a ON a.student_id=e.student_id
      AND a.schedule_id=e.schedule_id AND a.week_start_date=e.week_start_date
 GROUP BY e.student_id
)
SELECT st.id::text AS student_id, st.student_card_number, st.last_name, st.first_name,
       st.patronymic, st.email, st.enrollment_date::text AS enrollment_date,
       g.name AS group_name, sp.name AS specialty_name, sp.code AS specialty_code,
       sp.degree_level, d.name AS department_name, i.name AS institute_name, u.name AS university_name,
       stats.planned_lectures, stats.attended_lectures
FROM stats JOIN student st ON st.id=stats.student_id
JOIN student_group g ON g.id=st.group_id JOIN specialty sp ON sp.id=g.specialty_id
JOIN department d ON d.id=g.department_id JOIN institute i ON i.id=d.institute_id
JOIN university u ON u.id=i.university_id
ORDER BY stats.attended_lectures::numeric/stats.planned_lectures, stats.planned_lectures DESC, st.id
LIMIT 10
"""
matrix = []
for case in request["cases"]:
    p, actual = case["params"], case["report"]
    ids = storage.search_lecture_ids(p["term"])
    values = {"ids": ids, "start": p["period_start"], "end": p["period_end"]}
    expected = storage._pg_query(ORACLE, values)
    for student in expected:
        student["attendance_percent"] = round(100 * student["attended_lectures"] / student["planned_lectures"], 2)
    assert actual["students"] == expected, f"SQL oracle differs: {p}"
    courses = storage._pg_query("""
        SELECT c.id::text AS course_id, c.name AS course_name, c.semester,
               COUNT(DISTINCT l.id) AS lectures_count """ + ELIGIBLE + " GROUP BY c.id ORDER BY c.name", values)
    assert sorted(actual["matched_courses"], key=lambda c: c["course_id"]) == sorted(courses, key=lambda c: c["course_id"]), p
    assert actual["matched_lectures"] == sum(c["lectures_count"] for c in courses), p
    matrix.append({**p, "students": len(expected), "lectures": actual["matched_lectures"], "result": "PASS"})

pg = storage._pg_query("""SELECT
 (SELECT count(*) FROM student) students, (SELECT count(*) FROM student_group) groups,
 (SELECT count(*) FROM lecture) lectures, (SELECT count(*) FROM lecture_material) materials,
 (SELECT count(*) FROM schedule) schedules, (SELECT count(*) FROM attendance) attendance,
 (SELECT count(*) FROM student_course) electives,
 (SELECT count(*) FROM lecture WHERE is_special_discipline) special_lectures,
 current_user AS lab_role, has_table_privilege(current_user, 'student', 'UPDATE') AS can_update""", {})[0]
assert pg == {"students": 2000, "groups": 40, "lectures": 48, "materials": 48, "schedules": 1920,
              "attendance": 84156, "electives": 1013, "special_lectures": 27,
              "lab_role": "app_lab", "can_update": False}, pg
redis_keys = list(r.scan_iter(match="student:*"))
assert len(redis_keys) == r.dbsize() == 2000
orgs = list(storage._mongo["university"]["organization"].find({}))
mongo_groups = [g for u in orgs for i in u["institutes"] for d in i["departments"] for g in d["groups"]]
assert len(orgs) == 1 and len(mongo_groups) == 40
assert sum(len(g["students"]) for g in mongo_groups) == 2000
assert storage._mongo["university"]["materials"].count_documents({}) == 48
with storage._neo4j.session() as session:
    neo_counts = session.run("MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS n").data()
    counts = {row["label"]: row["n"] for row in neo_counts}
    assert counts == {"Department": 3, "Specialty": 1, "StudentGroup": 40, "Student": 2000,
                      "Course": 4, "Lecture": 48, "Schedule": 1920}, counts
    relations = session.run("MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY type").data()
    assert {x["type"] for x in relations} == {"BELONGS_TO", "ELECTED", "FOR_LECTURE", "HAS_COURSE",
        "HAS_LECTURE", "HAS_SCHEDULE", "HAS_SPECIALTY", "MEMBER_OF", "STUDIES"}, relations
    tags = session.run("MATCH (l:Lecture) RETURN l.pg_id AS id, l.department_id AS department_id, l.is_special_discipline AS is_special_discipline").data()
    assert session.run("MATCH (l:Lecture) WHERE l.requires_equipment IS NOT NULL RETURN count(l) AS n").single()["n"] == 0
pg_tags = storage._pg_query("SELECT id::text, department_id::text, is_special_discipline FROM lecture ORDER BY id", {})
assert sorted(tags, key=lambda x: x["id"]) == pg_tags
es_counts = {name: storage._es.count(index=name)["count"] for name in ("lecture_materials", "courses", "specialties")}
assert es_counts == {"lecture_materials": 48, "courses": 4, "specialties": 1}

partitions = storage._pg_query("SELECT tableoid::regclass::text AS partition, count(*) FROM attendance GROUP BY tableoid ORDER BY 1", {})
assert len(partitions) == 20 and sum(x["count"] for x in partitions) == 84156
explain = storage._pg_query("EXPLAIN (FORMAT JSON) SELECT count(*) FROM attendance WHERE week_start_date IN ('2025-09-08'::date, '2025-09-15'::date)", {})
plan = explain[0]["QUERY PLAN"]
def relation_names(node):
    out = [node["Relation Name"]] if "Relation Name" in node else []
    return out + [name for child in node.get("Plans", []) for name in relation_names(child)]
pruned = sorted(relation_names(plan[0]["Plan"]))
assert pruned == ["attendance_w1", "attendance_w2"], pruned

sample_ids = storage.search_lecture_ids("Базы данных")
samples = storage._pg_query("""SELECT l.id::text AS lecture_id, l.title, l.lecture_type,
 c.name AS course_name, left(m.content_text, 240) AS material_fragment
 FROM lecture l JOIN lecture_course c ON c.id=l.course_id
 JOIN lecture_material m ON m.lecture_id=l.id
 WHERE l.id=ANY(%(ids)s::uuid[]) AND l.lecture_type='Лекция'
 ORDER BY l.order_number LIMIT 5""", {"ids": sample_ids})
example = next(c for c in request["cases"] if c["params"]["term"] == "Базы данных"
               and c["params"]["period_end"] == "2025-12-31")
example_student = example["report"]["students"][0]
student_classes = storage._pg_query("""SELECT sc.id::text AS schedule_id, l.title,
 sc.scheduled_date::text AS date, COALESCE(a.is_present, false) AS is_present
 FROM student st JOIN student_group g ON g.id=st.group_id
 JOIN schedule sc ON sc.group_id=g.id JOIN lecture l ON l.id=sc.lecture_id
 LEFT JOIN attendance a ON a.student_id=st.id AND a.schedule_id=sc.id AND a.week_start_date=sc.week_start_date
 WHERE st.id=%(student)s::uuid AND l.id=ANY(%(ids)s::uuid[]) AND l.lecture_type='Лекция'
 AND sc.scheduled_date BETWEEN '2025-09-08'::date AND '2025-12-31'::date
 ORDER BY sc.scheduled_date, sc.id""", {"student": example_student["student_id"], "ids": sample_ids})
assert len(student_classes) == example_student["planned_lectures"]
assert sum(x["is_present"] for x in student_classes) == example_student["attended_lectures"]

zero = main.rank_students([{"group_id": "g", "schedule_ids": [1, 2],
                           "students": [{"id": "s", "card": "c"}]}], {})
assert zero[0]["attended"] == 0 and zero[0]["percent"] == 0
precision = main.rank_students([
    {"group_id": "g", "schedule_ids": range(30000), "students": [{"id": "low", "card": "c1"}]},
    {"group_id": "g", "schedule_ids": range(50000), "students": [{"id": "high", "card": "c2"}]}],
    {"low": 1, "high": 2})
assert [x["student_id"] for x in precision] == ["low", "high"]
try:
    storage.load_profiles(["23Бdoes-not-exist"])
except storage.InconsistentDataError:
    missing_pg = "PASS: controlled InconsistentDataError"
else:
    raise AssertionError("Missing PG student was silently accepted")

print(json.dumps({"matrix": matrix, "postgres": pg, "redis_students": len(redis_keys),
                  "mongo": {"organizations": len(orgs), "groups": len(mongo_groups), "students": 2000, "materials": 48},
                  "neo4j": counts, "relations": relations, "elasticsearch": es_counts,
                  "partition_counts": partitions, "pruned_relations": pruned,
                  "lecture_samples": samples, "student_example": {"student": example_student, "classes": student_classes}, "missing_pg": missing_pg,
                  "extra_checks": ["zero attendance", "sort before rounding", "secrets isolation", "Lab1 SELECT role", "Lab3 tags match PG/Neo4j"],
                  "versions": {"elasticsearch_server": storage._es.info()["version"]["number"],
                               "elasticsearch_client": importlib.metadata.version("elasticsearch")}}, ensure_ascii=False))
