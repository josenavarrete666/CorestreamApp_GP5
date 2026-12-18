"""Política de cookies/CSRF reutilizable, con nombres y rutas por audiencia."""

import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request, Response

from app.config import get_settings


@dataclass(frozen=True)
class AuthCookies:
    refresh_name: str
    csrf_name: str
    csrf_header: str
    refresh_path: str

    def set(self, response: Response, refresh_token: str, csrf_token: str) -> None:
        max_age = get_settings().REFRESH_TOKEN_EXPIRE_DAYS * 86_400
        secure = get_settings().ENVIRONMENT == "production"
        response.set_cookie(self.refresh_name, refresh_token, path=self.refresh_path,
                            httponly=True, max_age=max_age, secure=secure, samesite="strict")
        response.set_cookie(self.csrf_name, csrf_token, path="/", httponly=False,
                            max_age=max_age, secure=secure, samesite="strict")

    def clear(self, response: Response) -> None:
        response.delete_cookie(self.refresh_name, path=self.refresh_path)
        response.delete_cookie(self.csrf_name, path="/")

    def verify_csrf(self, request: Request) -> None:
        cookie = request.cookies.get(self.csrf_name)
        header = request.headers.get(self.csrf_header)
        if not cookie or not header or not secrets.compare_digest(cookie.encode(), header.encode()):
            raise HTTPException(403, "Token CSRF inválido o ausente")


BUSINESS_COOKIES = AuthCookies("refresh_token", "csrf_token", "x-csrf-token", "/api/auth")
PLATFORM_COOKIES = AuthCookies("platform_refresh_token", "platform_csrf_token",
                              "x-platform-csrf-token", "/api/platform/auth")
