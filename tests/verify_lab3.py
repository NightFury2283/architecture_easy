"""ЛР3: HTTP/JWT и независимый SQL-эталон. Без остановок сервисов и изменения данных."""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


def gateway_checks():
    import os
    import httpx
    import jwt
    import main

    checks, cases = [], []
    path = "/api/v1/labs/lab3/group-hours-report"
    params = {"group_name": "БСБО-01-23"}
    with httpx.Client(timeout=60) as client:
        gw, lab = "http://localhost:8000", os.environ["LAB3_URL"]
        login = client.post(gw + "/api/v1/auth/login", data={
            "username": os.environ["ANALYTICS_USER"], "password": os.environ["ANALYTICS_PASSWORD"]})
        assert login.status_code == 200
        user_token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {user_token}"}

        def check(name, response, expected):
            assert response.status_code == expected, (name, response.status_code, expected)
            checks.append({"name": name, "status": response.status_code})

        check("Gateway without JWT", client.get(gw + path, params=params), 401)
        check("Lab3 without JWT", client.get(lab + path, params=params), 401)
        check("User JWT directly to Lab3", client.get(lab + path, params=params, headers=headers), 401)
        for audience in ("lab1-service", "lab2-service"):
            wrong = main.create_service_token(audience)
            check(f"{audience} JWT rejected by Lab3", client.get(lab + path, params=params,
                  headers={"Authorization": f"Bearer {wrong}"}), 401)
        valid = main.create_service_token("lab3-service")
        accepted = client.get(lab + path, params=params,
                              headers={"Authorization": f"Bearer {valid}"})
        check("Lab3 service JWT accepted", accepted, 200)
        assert len(accepted.json()["students"]) == 50
        claims = jwt.decode(valid, options={"verify_signature": False})
        for name, changes in (("expired service JWT", {"exp": 1}),
                              ("wrong service token type", {"token_type": "user"})):
            bad = jwt.encode({**claims, **changes}, main.SERVICE_PRIVATE_KEY, algorithm="RS256")
            check(name, client.get(lab + path, params=params,
                  headers={"Authorization": f"Bearer {bad}"}), 401)
        without_exp = {key: value for key, value in claims.items() if key != "exp"}
        bad = jwt.encode(without_exp, main.SERVICE_PRIVATE_KEY, algorithm="RS256")
        check("service JWT without exp", client.get(lab + path, params=params,
              headers={"Authorization": f"Bearer {bad}"}), 401)

        for name, query, status in (
                ("unknown group", {"group_name": "БСБО-99-99"}, 404),
                ("blank group", {"group_name": "   "}, 400),
                ("reversed dates", {**params, "period_start": "2025-12-31", "period_end": "2025-09-08"}, 400),
                ("invalid date", {**params, "period_start": "2025-99-99"}, 422),
                ("missing group", {}, 422)):
            check(name, client.get(gw + path, params=query, headers=headers), status)

        lab1 = client.get(gw + "/api/v1/labs/lab1/attendance-report", headers=headers,
                          params={"term": "Базы данных", "period_start": "2025-09-08", "period_end": "2025-12-31"})
        check("Lab1 regression through Gateway", lab1, 200)
        assert len(lab1.json()["students"]) == 10
        lab2 = client.get(gw + "/api/v1/labs/lab2/classroom-capacity", headers=headers,
                          params={"semester": 5, "enrollment_year": 2023})
        check("Lab2 regression through Gateway", lab2, 200)
        assert len(lab2.json()["courses"]) == 4
        assert sum(len(course["lectures"]) for course in lab2.json()["courses"]) == 24

        periods = [
            {},
            {"period_start": "2025-09-08", "period_end": "2025-12-31"},
            {"period_start": "2025-09-01", "period_end": "2025-09-30"},
            {"period_start": "2027-01-01", "period_end": "2027-01-31"},
            {"period_start": "2025-11-01"},
            {"period_end": "2025-10-31"},
        ]
        for group_name in ("БСБО-01-23", "БСБО-20-23", "БСБО-40-23"):
            for period in periods:
                query = {"group_name": group_name, **period}
                response = client.get(gw + path, params=query, headers=headers)
                assert response.status_code == 200, (query, response.status_code)
                cases.append({"params": query, "report": response.json()})
        schema = client.get(gw + "/openapi.json").json()
        assert path in schema["paths"]
        flow = schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]["flows"]["password"]
        assert flow["tokenUrl"] == "/api/v1/auth/login"
    return {"checks": checks, "cases": cases}


def sql_checks(payload):
    import os
    import storage

    assert not {"JWT_SECRET", "ANALYTICS_PASSWORD", "SERVICE_PRIVATE_KEY_FILE", "ES_URL"} & set(os.environ)
    assert not Path("/run/secrets/service_private_key").exists()
    # Только _pg_query — транспорт SQL. Production SQL/Cypher и расчётные функции не используются.
    group_sql = """
    SELECT g.id::text AS group_id, g.name AS group_name, g.enrollment_year, g.curator,
      sp.id::text AS specialty_id, sp.name AS specialty_name, sp.code AS specialty_code,
      sp.degree_level, sp.duration_years, d.id::text AS department_id, d.name AS department_name,
      i.id::text AS institute_id, i.name AS institute_name,
      u.id::text AS university_id, u.name AS university_name,
      (SELECT count(*) FROM student st WHERE st.group_id=g.id) AS student_count
    FROM student_group g JOIN specialty sp ON sp.id=g.specialty_id
    JOIN department d ON d.id=g.department_id JOIN institute i ON i.id=d.institute_id
    JOIN university u ON u.id=i.university_id WHERE g.name=%(name)s
    """
    students_sql = """
    SELECT id::text AS student_id, student_card_number, first_name, last_name, patronymic, email,
      enrollment_date::text AS enrollment_date, group_id::text, department_id::text
    FROM student WHERE group_id=%(group_id)s::uuid
    """
    courses_sql = """
    SELECT c.id::text AS course_id, c.name AS course_name, c.specialty_id::text,
      c.semester, c.total_hours, c.is_elective
    FROM lecture_course c
    WHERE c.specialty_id=%(specialty_id)s::uuid
      AND EXISTS (SELECT 1 FROM lecture l WHERE l.course_id=c.id
                  AND l.department_id=%(department_id)s::uuid
                  AND l.lecture_type='Лекция' AND l.is_special_discipline)
    ORDER BY c.name, c.id
    """
    # Независимая реляционная выборка сохраняет пары студент–курс даже при пустом расписании.
    # COUNT DISTINCT отдельно от hours исключает подмену плана длительностью всего курса.
    eligible = """(NOT c.is_elective OR EXISTS (
        SELECT 1 FROM student_course ec WHERE ec.student_id=st.id AND ec.course_id=c.id))"""
    pairs_sql = """
    WITH selected_courses AS (
      SELECT c.* FROM lecture_course c WHERE c.specialty_id=%(specialty_id)s::uuid
        AND EXISTS (SELECT 1 FROM lecture x WHERE x.course_id=c.id
                    AND x.department_id=%(department_id)s::uuid
                    AND x.lecture_type='Лекция' AND x.is_special_discipline)
    )
    SELECT st.id::text AS student_id, c.id::text AS course_id,
    """ + eligible + """ AS is_enrolled,
      COUNT(DISTINCT sc.id) FILTER (WHERE """ + eligible + """ ) AS planned_lectures,
      COUNT(DISTINCT a.schedule_id) FILTER (WHERE a.is_present AND """ + eligible + """ ) AS attended_lectures
    FROM student st CROSS JOIN selected_courses c
    LEFT JOIN lecture l ON l.course_id=c.id AND l.department_id=%(department_id)s::uuid
                          AND l.lecture_type='Лекция' AND l.is_special_discipline
    LEFT JOIN schedule sc ON sc.lecture_id=l.id AND sc.group_id=st.group_id
       AND (%(start)s::date IS NULL OR sc.scheduled_date >= %(start)s::date)
       AND (%(end)s::date IS NULL OR sc.scheduled_date <= %(end)s::date)
    LEFT JOIN attendance a ON a.schedule_id=sc.id AND a.student_id=st.id
                            AND a.week_start_date=sc.week_start_date
    WHERE st.group_id=%(group_id)s::uuid
    GROUP BY st.id, c.id, c.is_elective
    """
    matrix, baselines = [], {}
    for case in payload["cases"]:
        query, actual = case["params"], case["report"]
        group_rows = storage._pg_query(group_sql, {"name": query["group_name"]})
        assert len(group_rows) == 1, query
        group = group_rows[0]
        assert actual["group"] == group, f"Group DTO differs: {query}"
        params = {"group_id": group["group_id"], "specialty_id": group["specialty_id"],
                  "department_id": group["department_id"],
                  "start": query.get("period_start"), "end": query.get("period_end")}
        students = storage._pg_query(students_sql, params)
        courses = storage._pg_query(courses_sql, params)
        stats = {(row["student_id"], row["course_id"]): row
                 for row in storage._pg_query(pairs_sql, params)}
        expected = []
        for student in students:
            student_courses = []
            for course in courses:
                row = stats[(student["student_id"], course["course_id"])]
                student_courses.append({**course, "is_enrolled": row["is_enrolled"],
                    "planned_lectures": row["planned_lectures"], "attended_lectures": row["attended_lectures"],
                    "planned_hours": 2 * row["planned_lectures"], "attended_hours": 2 * row["attended_lectures"]})
            expected.append({**student, "courses": student_courses,
                "total_planned_hours": sum(c["planned_hours"] for c in student_courses),
                "total_attended_hours": sum(c["attended_hours"] for c in student_courses)})
        expected.sort(key=lambda st: (st["last_name"], st["first_name"], st["patronymic"] or "", st["student_id"]))
        assert actual["students"] == expected, f"Students/course DTO or order differs: {query}"
        assert actual["period_start"] == query.get("period_start"), query
        assert actual["period_end"] == query.get("period_end"), query
        assert actual["academic_hours_per_lecture"] == 2
        assert len(expected) == group["student_count"] == 50, query
        assert len(courses) == 3, query
        assert [step["store"] for step in actual["steps"]] == ["PostgreSQL", "Neo4j", "PostgreSQL", "Redis", "MongoDB", "Lab3"]
        assert all(step["action"] and step["result"] for step in actual["steps"])
        if not query.get("period_start") and not query.get("period_end"):
            baselines[query["group_name"]] = {
                (st["student_id"], c["course_id"]): c["is_enrolled"] for st in actual["students"] for c in st["courses"]}
        if query.get("period_start") == "2027-01-01":
            assert all(st["total_planned_hours"] == st["total_attended_hours"] == 0 for st in actual["students"])
            enrollment = {(st["student_id"], c["course_id"]): c["is_enrolled"]
                          for st in actual["students"] for c in st["courses"]}
            assert enrollment == baselines[query["group_name"]], "Enrollment disappeared with empty period"
        matrix.append({"group_name": query["group_name"], "period_start": query.get("period_start"),
            "period_end": query.get("period_end"), "students": len(expected), "courses_per_student": len(courses),
            "planned_hours": sum(st["total_planned_hours"] for st in expected),
            "attended_hours": sum(st["total_attended_hours"] for st in expected),
            "elective_enrolled_students": sum(any(c["is_elective"] and c["is_enrolled"] for c in st["courses"]) for st in expected),
            "result": "PASS"})
    assert storage._pg_query("SELECT count(*) AS n FROM student", {})[0]["n"] == 2000
    return {"matrix": matrix, "extra_checks": ["all 50 students retained", "complete group/student/course DTOs",
        "zero hours in empty period", "elective enrollment independent of period", "inclusive and one-sided periods",
        "hours from distinct Schedule, not course.total_hours", "alphabetical student order", "secret isolation",
        "2000 students unchanged"]}


def host():
    root = Path(__file__).resolve().parents[1]
    source = Path(__file__).read_text(encoding="utf-8")

    def inside(service, role, payload):
        result = subprocess.run(["docker", "compose", "exec", "-T", service, "python", "-c", source, role],
                                input=json.dumps(payload, ensure_ascii=False), encoding="utf-8",
                                capture_output=True, cwd=root)
        if result.returncode:
            raise RuntimeError(f"{role} checks failed:\n{result.stderr[-6000:]}")
        return json.loads(result.stdout)

    print("Lab3: checking HTTP/JWT and 18 group/period combinations...", flush=True)
    http = inside("api-gateway", "gateway", {})
    print("Lab3: comparing all students, courses and hours against independent SQL...", flush=True)
    oracle = inside("lab3-service", "sql", http)
    example = next(c["report"] for c in http["cases"] if c["params"] == {"group_name": "БСБО-01-23"})
    courses = example["students"][0]["courses"]
    summary = [{"course_name": c["course_name"],
                "enrolled_students": sum(row["is_enrolled"] for st in example["students"] for row in st["courses"] if row["course_id"] == c["course_id"]),
                "planned_hours": sum(row["planned_hours"] for st in example["students"] for row in st["courses"] if row["course_id"] == c["course_id"]),
                "attended_hours": sum(row["attended_hours"] for st in example["students"] for row in st["courses"] if row["course_id"] == c["course_id"])} for c in courses]
    sample_student = next((st for st in example["students"] if any(c["is_elective"] and c["is_enrolled"] for c in st["courses"])), example["students"][0])
    generated = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec="seconds")
    result = {"generated_at_moscow": generated, "http_checks": http["checks"], "sql_checks": oracle,
              "summary": summary, "example_report": example}
    (root / "docs/lab3_test_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# ЛР3 — фактический журнал проверки", "", f"Прогон: {generated}.", "",
             "Проверка использует реальные HTTP-запросы и полный независимый SQL-эталон PostgreSQL. Ожидаемые данные не берутся из Neo4j, Redis, MongoDB или production SQL/functions. Сервисы не останавливаются; исходные данные не изменяются.", "",
             "## HTTP, JWT и регрессия ЛР1–2", "", "| Проверка | HTTP |", "|---|---:|"]
    lines += [f"| {row['name']} | {row['status']} |" for row in http["checks"]]
    lines += ["", "## Независимое SQL-сравнение", "",
              "Сравниваются полные поля группы, всех 50 студентов, каждого специального курса, порядок строк, is_enrolled, план/посещения и часы. Периоды включительны; прочерк означает отсутствие границы.", "",
              "| Группа | Начало | Конец | Студентов | Курсов у студента | План часов | Посещено часов | Записаны на электив | Результат |",
              "|---|---|---|---:|---:|---:|---:|---:|---|"]
    lines += [f"| {row['group_name']} | {row['period_start'] or '—'} | {row['period_end'] or '—'} | {row['students']} | {row['courses_per_student']} | {row['planned_hours']} | {row['attended_hours']} | {row['elective_enrolled_students']} | PASS |" for row in oracle["matrix"]]
    lines += ["", "## Основной запрос: БСБО-01-23, без ограничения периода", "", "```json",
              json.dumps({"group": example["group"], "courses_summary": summary}, ensure_ascii=False, indent=2), "```", "",
              "## Результаты каждого шага", "", "```json", json.dumps(example["steps"], ensure_ascii=False, indent=2), "```", "",
              "## Полный пример одного студента", "", "В JSON-файле сохранён полный ответ со всеми 50 студентами.", "",
              "```json", json.dumps(sample_student, ensure_ascii=False, indent=2), "```", "",
              "Плановые часы = число подходящих Schedule × 2. Посещённые часы = число истинных отметок этих занятий × 2. Невыбранный электив остаётся с is_enrolled=false и нулём часов; пустой период сохраняет все строки и сам факт записи.", "",
              "## Дополнительные проверки", ""]
    lines += [f"- {name}: PASS" for name in oracle["extra_checks"]]
    (root / "docs/lab3_test_log.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"PASS Lab3: {len(http['checks'])} HTTP/auth checks; {len(oracle['matrix'])} complete SQL comparisons.")
    print(json.dumps(summary, ensure_ascii=True))


if __name__ == "__main__":
    role = sys.argv[1] if len(sys.argv) > 1 else "host"
    if role == "gateway":
        print(json.dumps(gateway_checks(), ensure_ascii=False))
    elif role == "sql":
        print(json.dumps(sql_checks(json.load(sys.stdin)), ensure_ascii=False))
    else:
        host()
