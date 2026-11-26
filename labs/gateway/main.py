import os
import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel

JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ALGORITHM = "HS256"
TOKEN_TTL = timedelta(hours=12)
ADMIN_USER = os.environ["ANALYTICS_USER"]
ADMIN_PASSWORD = os.environ["ANALYTICS_PASSWORD"]
LAB1_URL = os.environ["LAB1_URL"]
LAB2_URL = os.environ["LAB2_URL"]
LAB3_URL = os.environ["LAB3_URL"]
SERVICE_PRIVATE_KEY = Path(os.environ["SERVICE_PRIVATE_KEY_FILE"]).read_bytes()
SERVICE_TOKEN_TTL = timedelta(seconds=60)

app = FastAPI(title="API Gateway", version="1.0.0",
              description="Единая точка входа: JWT-аутентификация и маршрутизация к сервисам лабораторных работ")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = int(TOKEN_TTL.total_seconds())

#проверка токена
def verify_jwt(token: str = Depends(oauth2_scheme)) -> dict:
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM],
                            issuer="api-gateway", audience="api-gateway",
                            options={"require": ["sub", "iss", "aud", "iat", "exp", "token_type"]})
        if claims["token_type"] != "user" or claims["sub"] != ADMIN_USER:
            raise jwt.InvalidTokenError("Неверное назначение токена")
        return claims
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Срок действия JWT истёк")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Невалидный JWT")

#прокси
def create_service_token(audience: str) -> str:
    """Закрытый RSA-ключ есть только у Gateway; лабам достаточно открытого."""
    now = datetime.now(timezone.utc)
    claims = {"sub": "api-gateway", "iss": "api-gateway", "aud": audience,
              "iat": now, "exp": now + SERVICE_TOKEN_TTL, "token_type": "service"}
    return jwt.encode(claims, SERVICE_PRIVATE_KEY, algorithm="RS256")

#3 выдача сервисного токена
async def forward(base_url: str, request: Request, audience: str) -> Response:
    """Сохранить путь и query, заменить пользовательский Bearer на сервисный."""
    service_token = create_service_token(audience)
    #пробуем перенаправить запрос в лабу (с новым токеном)
    #запрос в labs/lab1/main.py
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            upstream = await client.get(f"{base_url}{request.url.path}",
                                        params=request.query_params.multi_items(),
                                        headers={"Authorization": f"Bearer {service_token}"})
    except httpx.RequestError as exc: #если лаба не отвечает
        raise HTTPException(status_code=503, detail="Сервис лабораторной недоступен") from exc
    return Response(content=upstream.content, status_code=upstream.status_code,
                    media_type="application/json")

#1точка входа. логин
@app.post("/api/v1/auth/login", response_model=TokenResponse, tags=["Аутентификация"],
          summary="Получение JWT")
def login(form: OAuth2PasswordRequestForm = Depends()):
    """Сравнивает переданные значениея из формы"""
    username_ok = secrets.compare_digest(form.username.encode(), ADMIN_USER.encode())
    password_ok = secrets.compare_digest(form.password.encode(), ADMIN_PASSWORD.encode())
    if not (username_ok and password_ok):
        raise HTTPException(status_code=401, detail="Неверное имя пользователя или пароль")
    now = datetime.now(timezone.utc)
    #собираем payload
    payload = {"sub": form.username, "iss": "api-gateway", "aud": "api-gateway",
               "iat": now, "exp": now + TOKEN_TTL, "token_type": "user"}
    #получаем токен пользователя. о нём знает бразуер и gateway
    return TokenResponse(access_token=jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM))

#2 запрос от пользователя по лабе 1
@app.get("/api/v1/labs/lab1/attendance-report", tags=["Лабораторная работа №1"],
         summary="Студенты с минимальным процентом посещения лекций по термину",
         dependencies=[Depends(verify_jwt)])
async def lab1_attendance_report(
        request: Request,
        term: str = Query(..., min_length=1, description="Слово или фраза", examples=["Базы данных"]),
        period_start: date = Query(..., description="Начало периода, YYYY-MM-DD", examples=["2025-09-08"]),
        period_end: date = Query(..., description="Конец периода, YYYY-MM-DD", examples=["2025-12-31"]),
        limit: int = Query(10, ge=1, le=100, description="Сколько студентов вернуть")):
    # параметры объявлены для валидации и Swagger; в сервис уходит исходная строка запроса
    #если всё ок, пропускаем запрос к функции
    return await forward(LAB1_URL, request, "lab1-service")


@app.get("/api/v1/labs/lab2/classroom-capacity", tags=["Лабораторная работа №2"],
         summary="Вместимость аудитории для занятий с техническими средствами",
         dependencies=[Depends(verify_jwt)])
async def lab2_classroom_capacity(
        request: Request,
        semester: int = Query(..., ge=1, le=12, description="Семестр курса", examples=[5]),
        enrollment_year: int = Query(..., ge=1900, le=2100,
                                     description="Год набора группы", examples=[2023])):
    return await forward(LAB2_URL, request, "lab2-service")


@app.get("/api/v1/labs/lab3/group-hours-report", tags=["Лабораторная работа №3"],
         summary="Плановые и посещённые часы специальных дисциплин по группе",
         dependencies=[Depends(verify_jwt)])
async def lab3_group_hours_report(
        request: Request,
        group_name: str = Query(..., min_length=1, description="Точное название группы", examples=["БСБО-01-23"]),
        period_start: date | None = Query(None, description="Нижняя граница периода, включительно"),
        period_end: date | None = Query(None, description="Верхняя граница периода, включительно")):
    return await forward(LAB3_URL, request, "lab3-service")


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok", "service": "api-gateway"}
