"""Запускается внутри api-gateway; ключи и JWT не покидают контейнер."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

import main

request = json.load(sys.stdin)
path = "/api/v1/labs/lab1/attendance-report"
params = {"term": "Базы данных", "period_start": "2025-09-08", "period_end": "2025-12-31"}
checks = []


def check(name, response, expected):
    assert response.status_code == expected, f"{name}: {response.status_code}, expected {expected}"
    checks.append({"name": name, "status": response.status_code, "expected": expected})


with httpx.Client(timeout=60) as client:
    gw = "http://localhost:8000"
    lab = os.environ["LAB1_URL"]
    login = client.post(gw + "/api/v1/auth/login", data={
        "username": os.environ["ANALYTICS_USER"], "password": os.environ["ANALYTICS_PASSWORD"]})
    check("login", login, 200)
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    if request.get("mode") == "report":
        response = client.get(gw + path, params=request.get("params", params), headers=headers)
        print(json.dumps({"status": response.status_code, "report": response.json()}, ensure_ascii=False))
        sys.exit(0)

    check("wrong password", client.post(gw + "/api/v1/auth/login", data={
        "username": os.environ["ANALYTICS_USER"], "password": "deliberately-wrong"}), 401)
    check("gateway without token", client.get(gw + path, params=params), 401)
    check("lab without token", client.get(lab + path, params=params), 401)
    check("gateway malformed token", client.get(gw + path, params=params,
          headers={"Authorization": "Bearer invalid"}), 401)
    check("user token rejected by lab", client.get(lab + path, params=params, headers=headers), 401)

    user_claims = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=["HS256"],
                             issuer="api-gateway", audience="api-gateway")
    for field in ("exp", "iat", "iss", "aud", "sub", "token_type"):
        claims = dict(user_claims)
        del claims[field]
        bad = jwt.encode(claims, os.environ["JWT_SECRET"], algorithm="HS256")
        check(f"user missing {field}", client.get(gw + path, params=params,
              headers={"Authorization": f"Bearer {bad}"}), 401)
    for field, value in (("exp", 1), ("iss", "other"), ("aud", "lab1-service"),
                         ("sub", "other"), ("token_type", "service")):
        bad = jwt.encode({**user_claims, field: value}, os.environ["JWT_SECRET"], algorithm="HS256")
        check(f"user wrong {field}", client.get(gw + path, params=params,
              headers={"Authorization": f"Bearer {bad}"}), 401)
    forged = jwt.encode(user_claims, "wrong-secret", algorithm="HS256")
    check("user wrong signature", client.get(gw + path, params=params,
          headers={"Authorization": f"Bearer {forged}"}), 401)

    service_token = main.create_service_token("lab1-service")
    service_claims = jwt.decode(service_token, options={"verify_signature": False})
    check("valid service token", client.get(lab + path, params=params,
          headers={"Authorization": f"Bearer {service_token}"}), 200)
    check("service token rejected by gateway", client.get(gw + path, params=params,
          headers={"Authorization": f"Bearer {service_token}"}), 401)
    for field in ("exp", "iat", "iss", "aud", "sub", "token_type"):
        claims = dict(service_claims)
        del claims[field]
        bad = jwt.encode(claims, main.SERVICE_PRIVATE_KEY, algorithm="RS256")
        check(f"service missing {field}", client.get(lab + path, params=params,
              headers={"Authorization": f"Bearer {bad}"}), 401)
    for field, value in (("exp", 1), ("iss", "other"), ("aud", "lab3-service"),
                         ("sub", "other"), ("token_type", "user")):
        bad = jwt.encode({**service_claims, field: value}, main.SERVICE_PRIVATE_KEY, algorithm="RS256")
        check(f"service wrong {field}", client.get(lab + path, params=params,
              headers={"Authorization": f"Bearer {bad}"}), 401)
    wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = jwt.encode(service_claims, wrong_key, algorithm="RS256")
    check("service wrong signature", client.get(lab + path, params=params,
          headers={"Authorization": f"Bearer {forged}"}), 401)

    for name, changes, expected in (
            ("reversed dates", {"period_start": "2026-01-01", "period_end": "2025-01-01"}, 400),
            ("invalid date", {"period_start": "bad-date"}, 422),
            ("blank term", {"term": "   "}, 400),
            ("limit zero", {"limit": 0}, 422),
            ("limit too large", {"limit": 101}, 422)):
        check(name, client.get(gw + path, params={**params, **changes}, headers=headers), expected)

    terms = ["Архитектура бизнеса в высокотехнологичных отраслях", "Разработка мобильных приложений",
             "Базы данных", "Машинное обучение", "Введение", "квазарнесуществующий"]
    periods = [("2025-09-08", "2026-01-31"), ("2025-09-08", "2025-12-31"),
               ("2025-09-01", "2025-09-30"), ("2025-09-08", "2025-09-08"),
               ("2027-01-01", "2027-01-31")]
    cases = []
    for term in terms:
        for start, end in periods:
            query = {"term": term, "period_start": start, "period_end": end, "limit": 10}
            response = client.get(gw + path, params=query, headers=headers)
            assert response.status_code == 200, f"Report failed: {term}, {start}, status {response.status_code}"
            cases.append({"params": query, "report": response.json()})
    print(json.dumps({"checks": checks, "cases": cases,
                      "user_claims": user_claims, "service_claims": service_claims}, ensure_ascii=False))
