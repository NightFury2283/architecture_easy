import json

import psycopg2
import psycopg2.extras as ex
from pymongo import MongoClient
from neo4j import GraphDatabase
import redis
from elasticsearch import Elasticsearch, helpers

# --- 1. PostgreSQL ---


def load_pg(ds, dsn):
    print("Загрузка в PostgreSQL...")
    conn = psycopg2.connect(dsn)
    cur = conn.cursor()

    cur.execute("TRUNCATE university, institute, department, specialty, department_specialty, "
                "lecture_course, lecture, lecture_material, student_group, student, student_course, "
                "schedule, attendance CASCADE")

    def ins(table, rows):
        if not rows:
            return
        cols = list(rows[0].keys())
        query = f"INSERT INTO {table} ({','.join(cols)}) VALUES %s"
        ex.execute_values(
            cur, query, [tuple(r[c] for c in cols) for r in rows], page_size=5000)

    # порядок вставки соответствует внешним ключам
    tables_map = {
        "university": "universities", "institute": "institutes",
        "department": "departments", "specialty": "specialties",
        "department_specialty": "department_specialty", "student_group": "groups",
        "student": "students", "lecture_course": "lecture_courses",
        "student_course": "student_courses", "lecture": "lectures",
        "lecture_material": "lecture_materials", "schedule": "schedules",
        "attendance": "attendances"
    }

    for table, ds_key in tables_map.items():
        ins(table, ds[ds_key])

    conn.commit()
    conn.close()


def _batches(rows, size=1000):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


# --- 2. Redis: student:{номер зачётки} ---
def load_redis(ds, host, port, password):
    print("Загрузка в Redis...")
    r = redis.Redis(host=host, port=port, password=password, decode_responses=True)
    r.flushdb()
    pipe = r.pipeline()
    for s in ds["students"]:
        pipe.hset(f"student:{s['student_card_number']}", mapping={
            "id": s["id"], "student_card_number": s["student_card_number"],
            "first_name": s["first_name"], "last_name": s["last_name"],
            "patronymic": s["patronymic"], "email": s["email"],
            "enrollment_date": s["enrollment_date"].isoformat(),
            "group_id": s["group_id"], "department_id": s["department_id"]})
    pipe.execute()


# --- 3. MongoDB: организация (вуз -> институты -> кафедры -> специальности, группы -> студенты) и материалы ---
def load_mongo(ds, uri):
    print("Загрузка в MongoDB...")
    db = MongoClient(uri)["university"]
    db.organization.drop()
    db.materials.drop()

    specialty = {sp["id"]: sp for sp in ds["specialties"]}
    specialties_by_dep = {}
    for x in ds["department_specialty"]:
        sp = specialty[x["specialty_id"]]
        specialties_by_dep.setdefault(x["department_id"], []).append(
            {"_id": sp["id"], "name": sp["name"], "code": sp["code"], "is_primary": x["is_primary"]})
    students_by_group = {}
    for s in ds["students"]:
        students_by_group.setdefault(s["group_id"], []).append({
            "_id": s["id"], "student_card_number": s["student_card_number"],
            "full_name": f"{s['last_name']} {s['first_name']} {s['patronymic']}"})
    groups_by_dep = {}
    for g in ds["groups"]:
        groups_by_dep.setdefault(g["department_id"], []).append(
            {"_id": g["id"], "name": g["name"], "students": students_by_group.get(g["id"], [])})

    universities = []
    for u in ds["universities"]:
        institutes = []
        for i in (x for x in ds["institutes"] if x["university_id"] == u["id"]):
            departments = [{"_id": d["id"], "name": d["name"], "short_name": d["short_name"],
                            "specialties": specialties_by_dep.get(d["id"], []),
                            "groups": groups_by_dep.get(d["id"], [])}
                           for d in ds["departments"] if d["institute_id"] == i["id"]]
            institutes.append({"_id": i["id"], "name": i["name"], "short_name": i["short_name"],
                               "departments": departments})
        universities.append({"_id": u["id"], "name": u["name"], "short_name": u["short_name"],
                             "institutes": institutes})
    db.organization.insert_many(universities)

    course_of = {lec["id"]: lec["course_id"] for lec in ds["lectures"]}
    db.materials.insert_many([{"_id": m["id"], "lecture_id": m["lecture_id"],
                               "course_id": course_of[m["lecture_id"]],
                               "content_type": m["content_type"], "file_url": m["file_url"],
                               "metadata": json.loads(m["metadata"])}
                              for m in ds["lecture_materials"]])
    db.materials.create_index("lecture_id")
    db.materials.create_index("course_id")


# --- 4. Neo4j: одно ребро SCHEDULED на студента и проведение ---
def load_neo4j(ds, uri, user, pwd):
    print("Загрузка в Neo4j...")
    driver = GraphDatabase.driver(uri, auth=(user, pwd))
    with driver, driver.session() as s:
        for label in ["Student", "StudentGroup", "Department", "Specialty",
                      "Course", "Lecture"]:
            s.run(f"CREATE CONSTRAINT {label.lower()}_pg IF NOT EXISTS "
                  f"FOR (n:{label}) REQUIRE n.pg_id IS UNIQUE")

        s.execute_write(_write_graph, ds)


def _write_graph(tx, ds):
    # Все узлы и рёбра учебного графа сменяются одним коммитом.
    tx.run("MATCH (n) WHERE any(label IN labels(n) WHERE label IN $labels) DETACH DELETE n",
           labels=["Student", "StudentGroup", "Department", "Specialty", "Course", "Lecture", "Schedule"])
    def run(query, rows):
        for batch in _batches(rows):
            tx.run(query, rows=batch).consume()

    # узлы
    run("UNWIND $rows AS r MERGE (n:Department {pg_id: r.id}) SET n.name = r.name", ds["departments"])
    run("UNWIND $rows AS r MERGE (n:Specialty {pg_id: r.id}) SET n.name = r.name, n.code=r.code, n.degree_level=r.degree_level, n.duration_years=r.duration_years", ds["specialties"])
    run("UNWIND $rows AS r MERGE (n:StudentGroup {pg_id: r.id}) SET n.name = r.name, n.enrollment_year=r.enrollment_year, n.curator=r.curator", ds["groups"])
    run("UNWIND $rows AS r MERGE (n:Student {pg_id: r.id}) "
        "SET n.last_name = r.last_name, n.student_card_number = r.student_card_number", ds["students"])
    run("UNWIND $rows AS r MERGE (n:Course {pg_id: r.id}) "
        "SET n.name = r.name, n.is_elective = r.is_elective, n.semester=r.semester, n.total_hours=r.total_hours", ds["lecture_courses"])
    run("UNWIND $rows AS r MERGE (n:Lecture {pg_id: r.id}) "
        "SET n.title = r.title, n.type = r.lecture_type, n.requires_equipment = r.requires_equipment", ds["lectures"])

    # связи
    run("UNWIND $rows AS r MATCH (d:Department {pg_id: r.department_id}), (sp:Specialty {pg_id: r.specialty_id}) "
        "MERGE (d)-[:HAS_SPECIALTY]->(sp)", ds["department_specialty"])
    run("UNWIND $rows AS r MATCH (g:StudentGroup {pg_id: r.id}), (sp:Specialty {pg_id: r.specialty_id}) "
        "MERGE (g)-[:STUDIES]->(sp)", ds["groups"])
    run("UNWIND $rows AS r MATCH (g:StudentGroup {pg_id: r.id}), (d:Department {pg_id: r.department_id}) "
        "MERGE (g)-[:BELONGS_TO]->(d)", ds["groups"])
    run("UNWIND $rows AS r MATCH (st:Student {pg_id: r.id}), (g:StudentGroup {pg_id: r.group_id}) "
        "MERGE (st)-[:MEMBER_OF]->(g)", ds["students"])
    run("UNWIND $rows AS r MATCH (st:Student {pg_id: r.id}), (d:Department {pg_id: r.department_id}) "
        "MERGE (st)-[:BELONGS_TO]->(d)", ds["students"])
    run("UNWIND $rows AS r MATCH (st:Student {pg_id: r.student_id}), (c:Course {pg_id: r.course_id}) "
        "MERGE (st)-[:ELECTED]->(c)", ds["student_courses"])
    run("UNWIND $rows AS r MATCH (sp:Specialty {pg_id: r.specialty_id}), (c:Course {pg_id: r.id}) "
        "MERGE (sp)-[:HAS_COURSE]->(c)", ds["lecture_courses"])
    run("UNWIND $rows AS r MATCH (c:Course {pg_id: r.course_id}), (l:Lecture {pg_id: r.id}) "
        "MERGE (c)-[:HAS_LECTURE]->(l)", ds["lectures"])
    run("UNWIND $rows AS r MATCH (c:Course {pg_id:r.id}), (d:Department {pg_id:r.department_id}) "
        "MERGE (c)-[:BELONGS_TO]->(d)", ds["lecture_courses"])

    by_group = {}
    for student in ds["students"]:
        by_group.setdefault(student["group_id"], []).append(student["id"])
    elected = {(r["student_id"], r["course_id"]) for r in ds["student_courses"]}
    electives = {c["id"] for c in ds["lecture_courses"] if c["is_elective"]}
    course_of = {l["id"]: l["course_id"] for l in ds["lectures"]}
    marks = {(a["student_id"], a["schedule_id"]): a["is_present"] for a in ds["attendances"]}
    batch = []
    query = ("UNWIND $rows AS r MATCH (s:Student {pg_id:r.student}), (l:Lecture {pg_id:r.lecture}) "
             "CREATE (s)-[:SCHEDULED {schedule_id:r.schedule, date:r.date, is_present:r.present}]->(l)")
    for sc in ds["schedules"]:
        course = course_of[sc["lecture_id"]]
        for student in by_group.get(sc["group_id"], ()):
            if course in electives and (student, course) not in elected:
                continue
            batch.append(dict(student=student, lecture=sc["lecture_id"], schedule=sc["id"],
                              date=sc["scheduled_date"], present=marks.get((student, sc["id"]), False)))
            if len(batch) == 1000:
                tx.run(query, rows=batch).consume()
                batch = []
    if batch:
        tx.run(query, rows=batch).consume()


# --- 5. Elasticsearch: specialties, lecture_materials, courses ---
def load_es(ds, url):
    print("Загрузка в Elasticsearch...")
    es = Elasticsearch(url)
    russian_text = {"type": "text", "analyzer": "russian"}
    mappings = {
        "specialties": {"name": russian_text, "code": {"type": "keyword"}},
        "lecture_materials": {"content_text": russian_text, "lecture_id": {"type": "keyword"}},
        "courses": {"name": russian_text, "semester": {"type": "integer"},
                    "specialty_id": {"type": "keyword"}},
    }
    for index, properties in mappings.items():
        if es.indices.exists(index=index):
            es.indices.delete(index=index)
        es.indices.create(index=index, mappings={"properties": properties})

    actions = [{"_index": "specialties", "_id": sp["id"],
                "_source": {"name": sp["name"], "code": sp["code"]}} for sp in ds["specialties"]]
    actions += [{"_index": "courses", "_id": c["id"],
                 "_source": {"name": c["name"], "semester": c["semester"],
                             "specialty_id": c["specialty_id"]}} for c in ds["lecture_courses"]]
    actions += [{"_index": "lecture_materials", "_id": m["id"],
                 "_source": {"content_text": m["content_text"], "lecture_id": m["lecture_id"]}}
                for m in ds["lecture_materials"]]
    helpers.bulk(es, actions)
    es.indices.refresh(index=",".join(mappings))
