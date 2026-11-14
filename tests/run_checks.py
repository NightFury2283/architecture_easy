"""Запуск: python tests/run_checks.py из корня проекта. Docker должен работать."""
import argparse
import json
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description="Проверка ЛР1 через работающие контейнеры")
parser.add_argument("--check-outages", action="store_true",
                    help="дополнительно временно остановить Redis и Lab1 и проверить восстановление")
options = parser.parse_args()


def inside(service, script, payload):
    source = (ROOT / "tests" / script).read_text(encoding="utf-8")
    result = subprocess.run(["docker", "compose", "exec", "-T", service, "python", "-c", source],
                            input=json.dumps(payload, ensure_ascii=False), encoding="utf-8",
                            capture_output=True, cwd=ROOT)
    if result.returncode:
        raise RuntimeError(f"{script} failed:\n{result.stderr[-6000:]}")
    return json.loads(result.stdout)


def gateway(payload):
    return inside("api-gateway", "gateway_checks.py", payload)


def stores(payload):
    return inside("lab1-service", "storage_checks.py", payload)


print("Checking HTTP authentication, service JWT and report cases...", flush=True)
http = gateway({"mode": "suite"})
print(f"HTTP/auth: {len(http['checks'])} checks; reports: {len(http['cases'])}", flush=True)
print("Comparing all report fields with an independent PostgreSQL query...", flush=True)
data = stores({"cases": http["cases"]})
sample = next(c for c in http["cases"] if c["params"]["term"] == "Базы данных" and c["params"]["period_end"] == "2025-12-31")
card = sample["report"]["students"][0]["student_card_number"]
saved = stores({"mode": "cache", "action": "snapshot", "card": card})
cache_checks = []
try:
    for action in ("partial", "missing"):
        stores({"mode": "cache", "action": action, "card": card})
        result = gateway({"mode": "report", "params": sample["params"]})
        assert result["status"] == 200 and result["report"]["students"] == sample["report"]["students"]
        state = stores({"mode": "cache", "action": "inspect", "card": card})
        assert state["complete"] and 86000 <= state["ttl"] <= 86400, state
        cache_checks.append({"name": action, "status": 200, "ttl": state["ttl"], "result": "PASS"})
    stores({"mode": "cache", "action": "wrong_identity", "card": card})
    result = gateway({"mode": "report", "params": sample["params"]})
    assert result["status"] == 503, result["status"]
    cache_checks.append({"name": "valid but wrong cached identity", "status": 503, "result": "PASS"})
finally:
    stores({"mode": "cache", "action": "restore", "card": card, "snapshot": saved})
restored = gateway({"mode": "report", "params": sample["params"]})
assert restored["status"] == 200 and restored["report"]["students"] == sample["report"]["students"]

availability = []
for service in (("redis", "lab1-service") if options.check_outages else ()):
    print(f"Checking temporary unavailability of {service}...", flush=True)
    try:
        subprocess.run(["docker", "compose", "stop", service], cwd=ROOT, check=True, capture_output=True)
        unavailable = gateway({"mode": "report", "params": sample["params"]})
        assert unavailable["status"] == 503, (service, unavailable["status"])
    finally:
        subprocess.run(["docker", "compose", "start", service], cwd=ROOT, check=True, capture_output=True)
    for attempt in range(30):
        recovery = gateway({"mode": "report", "params": sample["params"]})
        if recovery["status"] == 200:
            break
        time.sleep(1)
    assert recovery["status"] == 200 and recovery["report"]["students"] == sample["report"]["students"]
    availability.append({"service": service, "unavailable_status": 503, "recovered_status": 200})

now = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec="seconds")
result = {"generated_at_moscow": now, "authentication": http["checks"],
          "user_claims_example": http["user_claims"], "service_claims_example": http["service_claims"],
          "storage": data, "cache_checks": cache_checks, "availability": availability, "example_report": sample["report"]}
(ROOT / "docs/lab1_test_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

log = ["# Лабораторная работа 1 — фактический журнал проверки", "",
       f"Прогон: {now}. Датасет seed 42, 40 групп × 50 = 2000 студентов.", "",
       "Проверки выполняются против запущенных контейнеров. Моки хранилищ не используются; SQL-эталон обходит реляционную модель без Neo4j и Redis.",
       "Входные lecture_id для эталона получены из реального простого поиска ES; отдельно приведены тексты найденных материалов.", "",
       "## Счётчики хранилищ и признак ЛР3", "", "```json", json.dumps({k: data[k] for k in ("postgres", "redis_students", "mongo", "neo4j", "elasticsearch", "versions")}, ensure_ascii=False, indent=2), "```", "",
       "## Аутентификация и валидация", "", "| Проверка | HTTP | Результат |", "|---|---:|---|"]
log += [f"| {x['name']} | {x['status']} | PASS |" for x in http["checks"]]
log += ["", "## Сверка выборки с независимым SQL", "", "Сравниваются все поля студентов, порядок топ-10, количество лекций и курсы периода.", "",
        "| Термин | Начало | Конец | Студентов | Лекций | Результат |", "|---|---|---|---:|---:|---|"]
log += [f"| {x['term']} | {x['period_start']} | {x['period_end']} | {x['students']} | {x['lectures']} | PASS |" for x in data["matrix"]]
log += ["", "## Восстановление и согласованность Redis", "", "```json", json.dumps(cache_checks, ensure_ascii=False, indent=2), "```", "",
        "Исходная карточка и её TTL восстановлены в finally. Повторный запрос после восстановления успешен.", "",
        "## Партиционирование", "", f"Для недель 08.09 и 15.09 план EXPLAIN читает только: {', '.join(data['pruned_relations'])}.", "", "```json", json.dumps(data["partition_counts"], indent=2), "```", "",
        "## Подтверждение нахождения термина в материалах", "", "```json", json.dumps(data["lecture_samples"], ensure_ascii=False, indent=2), "```", "",
        "## Ручная проверка одного студента", "", "```json", json.dumps(data["student_example"], ensure_ascii=False, indent=2), "```", "",
        "Процент = число is_present=true / число перечисленных занятий × 100. Отсутствующая отметка считается отсутствием.", "",
        "## Недоступность зависимостей", "", "```json", json.dumps(availability, ensure_ascii=False, indent=2), "```", "",
        ("После каждого временного отключения сервис запущен и повторный отчёт совпадает с исходным."
         if availability else "В этом прогоне проверки отключения не выполнялись: сервисы не останавливались."), "",
        "## Пример запроса и результаты каждого шага", "", "term=Базы данных, period_start=2025-09-08, period_end=2025-12-31, limit=10", "",
        "```json", json.dumps(sample["report"], ensure_ascii=False, indent=2), "```", "",
        "## Дополнительные проверки", ""]
log += [f"- {name}: PASS" for name in data["extra_checks"]]
log += [f"- Отсутствующая карточка PostgreSQL: {data['missing_pg']}", "", "Секреты, закрытые ключи и готовые Bearer JWT в журнал не выводятся.", ""]
(ROOT / "docs/lab1_test_log.md").write_text("\n".join(log), encoding="utf-8")
print(f"PASS: {len(http['checks'])} HTTP/auth checks, {len(data['matrix'])} SQL comparisons, {len(cache_checks)} cache scenarios, {len(availability)} recovery scenarios.")
print("Reports written to docs/lab1_test_log.md and docs/lab1_test_results.json")
