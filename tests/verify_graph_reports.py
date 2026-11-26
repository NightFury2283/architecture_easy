"""Проверка трёх отчётов через Gateway на учебном наборе, без изменений в БД."""
import json
import subprocess
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def sql(query):
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
         "-U", "app_lab", "-d", "practice_db"],
        input="SELECT row_to_json(q) FROM (" + query + ") q;", encoding="utf-8",
        capture_output=True, check=True)
    return [json.loads(line) for line in result.stdout.splitlines()]


def request(path, *, token=None, form=None, params=None):
    url = "http://localhost:8000/api/v1/" + path
    if params:
        url += "?" + urlencode(params)
    req = Request(url, data=urlencode(form).encode() if form else None,
                  headers={"Authorization": "Bearer " + token} if token else {})
    with urlopen(req, timeout=60) as response:
        return json.load(response)


def check_route(report, stores):
    assert [s["store"] for s in report["steps"] if s["store"] not in ("Python", "Lab3")] == stores


def main():
    env = dict(line.split("=", 1) for line in Path("labs/.env").read_text(encoding="utf-8-sig").splitlines()
               if "=" in line and not line.startswith("#"))
    token = request("auth/login", form={"username": env["ANALYTICS_USER"],
                                       "password": env["ANALYTICS_PASSWORD"]})["access_token"]
    dates = {"period_start": "2025-09-08", "period_end": "2025-12-31"}
    path1 = "labs/lab1/attendance-report"
    r1 = request(path1, token=token, params={"term": "Базы данных", **dates})
    check_route(r1, ["Elasticsearch", "Neo4j", "PostgreSQL", "Redis"])
    ranked = sql("""
        SELECT st.id, count(*) plan, count(*) FILTER (WHERE a.is_present) actual
        FROM schedule sc JOIN lecture l ON l.id=sc.lecture_id JOIN student st ON st.group_id=sc.group_id
        JOIN lecture_course c ON c.id=l.course_id
        LEFT JOIN attendance a ON a.schedule_id=sc.id AND a.student_id=st.id AND a.week_start_date=sc.week_start_date
        WHERE l.lecture_type='Лекция' AND sc.scheduled_date BETWEEN '2025-09-08' AND '2025-12-31'
          AND EXISTS (SELECT 1 FROM lecture_material m WHERE m.lecture_id=l.id AND m.content_text LIKE '%Базы данных%')
          AND (NOT c.is_elective OR EXISTS (SELECT 1 FROM student_course e WHERE e.student_id=st.id AND e.course_id=c.id))
        GROUP BY st.id ORDER BY count(*) FILTER (WHERE a.is_present)::numeric/count(*), count(*) DESC, st.id LIMIT 10
    """)
    assert ranked and [(s["student_id"], s["planned_lectures"], s["attended_lectures"]) for s in r1["students"]] == [
        (s["id"], s["plan"], s["actual"]) for s in ranked]

    path2 = "labs/lab2/classroom-capacity"
    r2 = request(path2, token=token, params={"semester": 5, "enrollment_year": 2023})
    check_route(r2, ["Neo4j", "PostgreSQL"])
    sessions = sql("""
        SELECT sc.id, l.id lecture, g.id grp,
               l.lecture_type='Лекция' AND g.department_id=c.department_id special, count(*) listeners
        FROM schedule sc JOIN lecture l ON l.id=sc.lecture_id JOIN lecture_course c ON c.id=l.course_id
        JOIN student_group g ON g.id=sc.group_id JOIN student st ON st.group_id=g.id
        WHERE l.requires_equipment AND c.semester=5 AND g.enrollment_year=2023
          AND (NOT c.is_elective OR EXISTS (SELECT 1 FROM student_course e WHERE e.course_id=c.id AND e.student_id=st.id))
        GROUP BY sc.id,l.id,g.id,c.id
    """)
    capacity, flags = {}, {}
    for s in sessions:
        lid = s["lecture"]
        capacity[lid] = max(capacity.get(lid, 0), s["listeners"])
        flags[lid, s["grp"]] = s["special"]
    lessons = [l for c in r2["courses"] for l in c["lectures"]]
    assert capacity and {l["lecture_id"]: l["required_room_capacity"] for l in lessons} == capacity
    assert {(l["lecture_id"], g["group_id"]): g["is_special_discipline"] for l in lessons for g in l["groups"]} == flags

    path3 = "labs/lab3/group-hours-report"
    group = {"group_name": "БСБО-01-23"}
    r3 = request(path3, token=token, params={**group, **dates})
    check_route(r3, ["Neo4j", "Redis", "MongoDB"])
    expected = sql("""
        SELECT st.id, c.id course, 2*count(sc.id) plan, 2*count(sc.id) FILTER (WHERE a.is_present) actual
        FROM student_group g JOIN student st ON st.group_id=g.id
        JOIN lecture_course c ON c.specialty_id=g.specialty_id AND c.department_id=g.department_id
        JOIN lecture l ON l.course_id=c.id AND l.lecture_type='Лекция'
        LEFT JOIN schedule sc ON sc.lecture_id=l.id AND sc.group_id=g.id
             AND sc.scheduled_date BETWEEN '2025-09-08' AND '2025-12-31'
             AND (NOT c.is_elective OR EXISTS (SELECT 1 FROM student_course e WHERE e.course_id=c.id AND e.student_id=st.id))
        LEFT JOIN attendance a ON a.schedule_id=sc.id AND a.student_id=st.id AND a.week_start_date=sc.week_start_date
        WHERE g.name='БСБО-01-23' GROUP BY st.id,c.id
    """)
    actual = {(s["student_id"], c["course_id"]): (c["planned_hours"], c["attended_hours"])
              for s in r3["students"] for c in s["courses"]}
    assert expected and actual == {(x["id"], x["course"]): (x["plan"], x["actual"]) for x in expected}
    empty = request(path3, token=token, params={**group, "period_start": "2030-01-01"})
    assert [s["student_id"] for s in empty["students"]] == [s["student_id"] for s in r3["students"]]
    assert all(s["total_planned_hours"] == s["total_attended_hours"] == 0 for s in empty["students"])
    print(f"OK: 3 routes, {len(ranked)} ranked students, {len(sessions)} class meetings, "
          f"{len(actual)} student/course totals and an empty period")


if __name__ == "__main__":
    main()
