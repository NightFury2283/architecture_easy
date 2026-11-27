import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


service_bearer = HTTPBearer(auto_error=False)


def service_token_verifier(public_key: bytes, audience: str):
    def verify_service_token(credentials: HTTPAuthorizationCredentials | None = Depends(service_bearer)) -> dict:
        try:
            if credentials is None:
                raise jwt.InvalidTokenError("Отсутствует Bearer")
            claims = jwt.decode(credentials.credentials, public_key,
                                algorithms=["RS256"], issuer="api-gateway", audience=audience,
                                options={"require": ["sub", "iss", "aud", "iat", "exp", "token_type"]})
            if claims["token_type"] != "service" or claims["sub"] != "api-gateway":
                raise jwt.InvalidTokenError("Неверное назначение сервисного токена")
            return claims
        except jwt.InvalidTokenError as exc:
            raise HTTPException(401, "Невалидный или просроченный сервисный JWT",
                                headers={"WWW-Authenticate": "Bearer"}) from exc

    return verify_service_token
