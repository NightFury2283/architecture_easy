import os
from datetime import date, datetime, timedelta, timezone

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

app = FastAPI(title="API Gateway", version="1.0.0",
              description="Единая точка входа: JWT-аутентификация и маршрутизация к сервисам лабораторных работ")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


def verify_jwt(token: str = Depends(oauth2_scheme)) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Срок действия JWT истёк")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Невалидный JWT")


async def forward(base_url: str, request: Request) -> Response:
    """Проксирует GET в сервис лабораторной: тот же путь, те же параметры и токен."""
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            upstream = await client.get(f"{base_url}{request.url.path}?{request.url.query}",
                                        headers={"Authorization": request.headers["Authorization"]})
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail=f"Сервис лабораторной недоступен: {exc}")
    return Response(content=upstream.content, status_code=upstream.status_code,
                    media_type="application/json")


@app.post("/api/v1/auth/login", response_model=TokenResponse, tags=["Аутентификация"],
          summary="Получение JWT")
def login(form: OAuth2PasswordRequestForm = Depends()):
    if form.username != ADMIN_USER or form.password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Неверное имя пользователя или пароль")
    payload = {"sub": form.username, "exp": datetime.now(timezone.utc) + TOKEN_TTL}
    return TokenResponse(access_token=jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM))


@app.get("/api/v1/labs/lab1/attendance-report", tags=["Лабораторная работа №1"],
         summary="10 студентов с минимальным процентом посещения лекций по термину",
         dependencies=[Depends(verify_jwt)])
async def lab1_attendance_report(
        request: Request,
        term: str = Query(..., min_length=2, description="Термин или фраза"),
        period_start: date = Query(..., description="Начало периода, YYYY-MM-DD"),
        period_end: date = Query(..., description="Конец периода, YYYY-MM-DD")):
    # параметры объявлены для валидации и Swagger; в сервис уходит исходная строка запроса
    return await forward(LAB1_URL, request)
