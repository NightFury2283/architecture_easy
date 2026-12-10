"""Run after the initial snapshot and registration. Only creates its own demo student."""
import json
import subprocess
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "--env-file", "labs/.env", "-f", "cdc/compose.yaml", "exec", "-T"]


def run(service, *args):
    return subprocess.check_output(COMPOSE + [service, *args], cwd=ROOT, encoding="utf-8").strip()


def sql(statement):
    return run("postgres", "psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-U", "admin", "-d", "practice_db", "-c", statement)


def check_status():
    with urlopen("http://localhost:18083/connectors?expand=status", timeout=10) as response:
        connectors = json.load(response)
    required = {"postgres-source","elastic-sink","redis-cards","neo4j-graph","mongo-departments","mongo-organization"}
    for name in sorted(required):
        status = connectors[name]["status"]
        if not status["tasks"] or any(task["state"] != "RUNNING" for task in status["tasks"]):
            raise RuntimeError(status)


def read_names(student_id, card):
    try:
        with urlopen("http://localhost:19200/practice.public.student/_doc/" + student_id, timeout=5) as response:
            elastic = json.load(response)["_source"]["last_name"]
    except HTTPError as exc:
        if exc.code != 404:
            raise
        elastic = ""
    redis = run("redis", "redis-cli", "--no-auth-warning", "-a", "mypassword", "--raw", "HGET", "student:"+card, "last_name")
    graph = run("neo4j", "cypher-shell", "-u", "neo4j", "-p", "mysecretpassword", "--format", "plain",
                "MATCH (s:Student {pg_id:'"+student_id+"'})-[:MEMBER_OF]->(:StudentGroup) RETURN s.last_name AS name")
    names = graph.splitlines()[1:]
    pipeline = [{"$unwind":"$"+p} for p in ("institutes","institutes.departments","institutes.departments.groups","institutes.departments.groups.students")]
    pipeline += [{"$replaceWith":"$institutes.departments.groups.students"},{"$match":{"_id":student_id}}]
    mongo = run("mongodb", "mongosh", "--quiet", "-u", "admin", "-p", "secret", "--authenticationDatabase", "admin", "university",
                "--eval", "print(db.organization.aggregate("+json.dumps(pipeline)+").toArray().map(s=>s.full_name.split(' ')[0]).join(','))")
    return [elastic, redis, ",".join(n.strip('"') for n in names), mongo]


def wait_for(student_id, card, expected):
    end = time.monotonic() + 180
    while True:
        actual = read_names(student_id, card)
        if actual == [expected]*4:
            print("OK", expected or "DELETE", flush=True)
            return
        if time.monotonic() >= end:
            check_status()
            raise RuntimeError(f"Expected {expected!r}; Elasticsearch, Redis, Neo4j, MongoDB: {actual}")
        time.sleep(2)


def verify_reports():
    settings = dict(line.split("=", 1) for line in (ROOT / "labs/.env").read_text(
        encoding="utf-8-sig").splitlines() if "=" in line and not line.startswith("#"))
    base = "http://localhost:18000/api/v1"
    credentials = urlencode({"username": settings["ANALYTICS_USER"], "password": settings["ANALYTICS_PASSWORD"]}).encode()
    with urlopen(base + "/auth/login", data=credentials, timeout=15) as response:
        token = json.load(response)["access_token"]
    cases = [
        ("lab1/attendance-report", {"term": "Базы данных", "period_start": "2025-09-08", "period_end": "2025-12-31"}, "students", 10),
        ("lab2/classroom-capacity", {"semester": 5, "enrollment_year": 2023}, "courses", None),
        ("lab3/group-hours-report", {"group_name": "БСБО-01-23"}, "students", 50)]
    for path, params, field, expected in cases:
        request = Request(base + "/labs/" + path + "?" + urlencode(params), headers={"Authorization": "Bearer " + token})
        with urlopen(request, timeout=90) as response:
            report = json.load(response)
        count = len(report[field])
        if not count or (expected is not None and count != expected):
            raise RuntimeError(f"{path}: {count} rows")
        print(path, count)


if __name__ == "__main__":
    check_status()
    student_id = str(uuid.uuid4())
    card = "CDC-" + student_id[:8]
    if int(sql("SELECT count(*) FROM student_group")) == 0:
        raise RuntimeError("Seed PostgreSQL first")
    try:
        sql(f"""INSERT INTO student(id, group_id, department_id, first_name, last_name, student_card_number)
            SELECT '{student_id}', id, department_id, 'Test', 'Created', '{card}' FROM student_group ORDER BY id LIMIT 1""")
        wait_for(student_id, card, "Created")
        sql(f"UPDATE student SET last_name='Updated' WHERE id='{student_id}'")
        wait_for(student_id, card, "Updated")
    finally:
        sql(f"DELETE FROM student WHERE id='{student_id}'")
    wait_for(student_id, card, "")
    verify_reports()
