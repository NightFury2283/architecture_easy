"""ЛР2: HTTP/JWT и независимый SQL-эталон. Не останавливает сервисы и не меняет БД."""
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
    path = "/api/v1/labs/lab2/classroom-capacity"
    params = {"semester": 5, "enrollment_year": 2023}
    with httpx.Client(timeout=60) as client:
        gw, lab = "http://localhost:8000", os.environ["LAB2_URL"]
        response = client.post(gw + "/api/v1/auth/login", data={
            "username": os.environ["ANALYTICS_USER"], "password": os.environ["ANALYTICS_PASSWORD"]})
        assert response.status_code == 200
        user_token = response.json()["access_token"]
        headers = {"Authorization": f"Bearer {user_token}"}

        def check(name, response, expected):
            assert response.status_code == expected, (name, response.status_code, expected)
            checks.append({"name": name, "status": response.status_code})

        check("Gateway without JWT", client.get(gw + path, params=params), 401)
        check("Lab2 without JWT", client.get(lab + path, params=params), 401)
        check("User JWT directly to Lab2", client.get(lab + path, params=params, headers=headers), 401)
        wrong_audience = main.create_service_token("lab1-service")
        check("Lab1 service JWT rejected by Lab2", client.get(lab + path, params=params,
              headers={"Authorization": f"Bearer {wrong_audience}"}), 401)
        valid = main.create_service_token("lab2-service")
        check("Lab2 service JWT accepted", client.get(lab + path, params=params,
              headers={"Authorization": f"Bearer {valid}"}), 200)
        claims = jwt.decode(valid, options={"verify_signature": False})
        for name, changes in (("expired", {"exp": 1}), ("wrong type", {"token_type": "user"})):
            bad = jwt.encode({**claims, **changes}, main.SERVICE_PRIVATE_KEY, algorithm="RS256")
            check(name, client.get(lab + path, params=params,
                  headers={"Authorization": f"Bearer {bad}"}), 401)
        del claims["exp"]
        bad = jwt.encode(claims, main.SERVICE_PRIVATE_KEY, algorithm="RS256")
        check("service JWT without exp", client.get(lab + path, params=params,
              headers={"Authorization": f"Bearer {bad}"}), 401)
        for name, query in (("semester zero", {**params, "semester": 0}),
                            ("semester above 12", {**params, "semester": 13}),
                            ("invalid year", {**params, "enrollment_year": "bad"}),
                            ("missing year", {"semester": 5})):
            check(name, client.get(gw + path, params=query, headers=headers), 422)
        old = client.get(gw + "/api/v1/labs/lab1/attendance-report", headers=headers,
                         params={"term": "Базы данных", "period_start": "2025-09-08", "period_end": "2025-12-31"})
        check("Lab1 regression through Gateway", old, 200)
        assert len(old.json()["students"]) == 10
        for semester in range(1, 9):
            for year in (2022, 2023, 2024):
                query = {"semester": semester, "enrollment_year": year}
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
    import main
    import storage
    assert not {"JWT_SECRET", "ANALYTICS_PASSWORD", "SERVICE_PRIVATE_KEY_FILE", "ES_URL", "REDIS_HOST"} & set(os.environ)
    sql = """
    SELECT c.id::text AS course_id, c.name AS course_name, c.semester, c.total_hours, c.is_elective,
      sp.id::text AS specialty_id, sp.name AS specialty_name, sp.code AS specialty_code,
      sp.degree_level, sp.duration_years AS specialty_duration_years,
      l.id::text AS lecture_id, l.title, l.annotation, l.lecture_type, l.order_number,
      l.requires_equipment, l.is_special_discipline, l.department_id::text AS department_id,
      d.name AS department_name, i.name AS institute_name, u.name AS university_name,
      g.id::text AS group_id, g.name AS group_name, g.enrollment_year,
      COUNT(DISTINCT sc.id) AS scheduled_classes_count,
      array_agg(DISTINCT st.id::text) AS student_ids
    FROM lecture_course c JOIN specialty sp ON sp.id=c.specialty_id
    JOIN lecture l ON l.course_id=c.id JOIN department d ON d.id=l.department_id
    JOIN institute i ON i.id=d.institute_id JOIN university u ON u.id=i.university_id
    JOIN schedule sc ON sc.lecture_id=l.id
    JOIN student_group g ON g.id=sc.group_id AND g.specialty_id=c.specialty_id
    JOIN student st ON st.group_id=g.id
    WHERE c.semester=%(semester)s AND g.enrollment_year=%(enrollment_year)s AND l.requires_equipment
      AND (NOT c.is_elective OR EXISTS (
        SELECT 1 FROM student_course ec WHERE ec.student_id=st.id AND ec.course_id=c.id))
    GROUP BY c.id, sp.id, l.id, d.id, i.id, u.id, g.id
    ORDER BY c.name, c.id, l.order_number, l.id, g.name, g.id
    """
    course_fields = ("course_id", "course_name", "semester", "total_hours", "is_elective", "specialty_id",
                     "specialty_name", "specialty_code", "degree_level", "specialty_duration_years")
    lecture_fields = ("lecture_id", "course_id", "title", "annotation", "lecture_type", "order_number",
                      "requires_equipment", "is_special_discipline", "department_id", "department_name",
                      "institute_name", "university_name")
    matrix = []
    for case in payload["cases"]:
        rows = storage._pg_query(sql, case["params"])
        courses, lectures, course_students, lecture_students = {}, {}, {}, {}
        for row in rows:
            cid, lid = row["course_id"], row["lecture_id"]
            if cid not in courses:
                courses[cid] = {**{k: row[k] for k in course_fields}, "lectures": []}
                course_students[cid] = set()
            if lid not in lectures:
                lectures[lid] = {**{k: row[k] for k in lecture_fields}, "groups": [], "scheduled_classes_count": 0}
                lecture_students[lid] = set()
                courses[cid]["lectures"].append(lectures[lid])
            group = {k: row[k] for k in ("group_id", "group_name", "enrollment_year", "scheduled_classes_count")}
            group["listeners_count"] = len(row["student_ids"])
            lectures[lid]["groups"].append(group)
            lectures[lid]["scheduled_classes_count"] += row["scheduled_classes_count"]
            lecture_students[lid].update(row["student_ids"])
            course_students[cid].update(row["student_ids"])
        for lid, lecture in lectures.items():
            lecture["total_listeners_count"] = len(lecture_students[lid])
            lecture["required_room_capacity"] = max(g["listeners_count"] for g in lecture["groups"])
        for cid, course in courses.items():
            course["total_enrolled_students"] = len(course_students[cid])
            course["required_room_capacity"] = max(l["required_room_capacity"] for l in course["lectures"])
        expected = list(courses.values())
        assert case["report"]["courses"] == expected, f"SQL oracle differs: {case['params']}"
        matrix.append({**case["params"], "courses": len(expected), "lectures": len(lectures), "result": "PASS"})
    positive = next(c["report"] for c in payload["cases"] if c["params"] == {"semester": 5, "enrollment_year": 2023})
    assert len(positive["courses"]) == 4
    assert sum(len(c["lectures"]) for c in positive["courses"]) == 24
    assert {l["lecture_type"] for c in positive["courses"] for l in c["lectures"]} == {"Лекция", "Практика"}
    sample = [{"lecture_id": "l", "course_id": "c", "group_id": "g", "schedule_ids": ["a", "a"], "student_ids": ["s", "s"]},
              {"lecture_id": "l", "course_id": "c", "group_id": "g", "schedule_ids": ["a", "b"], "student_ids": ["s", "t"]}]
    aggregated = main.summarize_audience(sample)
    assert aggregated["l"]["student_ids"] == {"s", "t"} and aggregated["l"]["schedule_ids"] == {"a", "b"}
    assert main.summarize_audience([{**sample[0], "student_ids": []}]) == {}
    assert storage._pg_query("SELECT count(*) AS n FROM student", {})[0]["n"] == 2000
    return {"matrix": matrix, "extra_checks": ["deduplication", "empty group", "both lesson types", "secret isolation", "2000 students unchanged"]}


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

    print("Lab2: checking HTTP/JWT and 24 query combinations...", flush=True)
    http = inside("api-gateway", "gateway", {})
    print("Lab2: comparing complete responses against independent SQL...", flush=True)
    oracle = inside("lab2-service", "sql", http)
    example = next(c["report"] for c in http["cases"] if c["params"] == {"semester": 5, "enrollment_year": 2023})
    summary = [{"course": c["course_name"], "lessons": len(c["lectures"]),
                "total_listeners": c["total_enrolled_students"], "required_capacity": c["required_room_capacity"]}
               for c in example["courses"]]
    generated = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec="seconds")
    result = {"generated_at_moscow": generated, "http_checks": http["checks"], "sql_checks": oracle,
              "summary": summary, "example_report": example}
    (root / "docs/lab2_test_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sample = {**example["courses"][0], "lectures": [{**example["courses"][0]["lectures"][0],
              "groups": example["courses"][0]["lectures"][0]["groups"][:3]}]}
    lines = ["# ЛР2 — фактический журнал проверки", "", f"Прогон: {generated}.", "",
             "Проверка использует реальные HTTP и хранилища. SQL-эталон строится по полной реляционной модели без Neo4j и MongoDB. Базы не изменяются; сервисы не останавливаются.", "",
             "## HTTP и JWT", "", "| Проверка | HTTP |", "|---|---:|"]
    lines += [f"| {c['name']} | {c['status']} |" for c in http["checks"]]
    lines += ["", "## Независимое SQL-сравнение", "", "Сравнены все поля курсов/занятий/групп, состав результата, уникальные слушатели и вместимость.", "",
              "| Семестр | Год набора | Курсов | Занятий | Результат |", "|---:|---:|---:|---:|---|"]
    lines += [f"| {c['semester']} | {c['enrollment_year']} | {c['courses']} | {c['lectures']} | PASS |" for c in oracle["matrix"]]
    lines += ["", "## Основной запрос: 5 / 2023", "", "```json", json.dumps(summary, ensure_ascii=False, indent=2), "```", "",
              "## Промежуточные результаты каждого шага", "", "```json", json.dumps(example["steps"], ensure_ascii=False, indent=2), "```", "",
              "## Пример полных полей курса и занятия", "", "Показано одно занятие и первые три группы; полный JSON сохранён отдельно.", "",
              "```json", json.dumps(sample, ensure_ascii=False, indent=2), "```", "",
              "## Дополнительные проверки", ""]
    lines += [f"- {name}: PASS" for name in oracle["extra_checks"]]
    (root / "docs/lab2_test_log.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"PASS Lab2: {len(http['checks'])} HTTP/auth checks; {len(oracle['matrix'])} SQL comparisons.")
    print(json.dumps(summary, ensure_ascii=True))


if __name__ == "__main__":
    role = sys.argv[1] if len(sys.argv) > 1 else "host"
    if role == "gateway":
        print(json.dumps(gateway_checks(), ensure_ascii=False))
    elif role == "sql":
        print(json.dumps(sql_checks(json.load(sys.stdin)), ensure_ascii=False))
    else:
        host()
