"""Identidad de plataforma candidata: no registra endpoints de contenido empresarial."""

import secrets

from fastapi import APIRouter, Depends, Request, Response

from app.audit import set_platform_actor
from app.config import get_settings
from app.middleware.auth_cookies import PLATFORM_COOKIES
from app.middleware.rate_limit import rate_limit_login
from app.schemas.tenancy import (
    PlatformClaims,
    PlatformProfile,
    PlatformTokenResponse,
    ScopedLogin,
    ScopedRefresh,
)
from app.services.tenant_auth_service import (
    auth_state_ready,
    get_platform_claims,
    get_platform_principal,
    invalid_token,
    platform_login,
    platform_token_pair,
    resolve_platform_principal,
    revoke_logout_credentials,
    revoke_scoped_token,
    verify_platform_token,
)
from app.tenancy import PlatformPrincipal

router = APIRouter(prefix="/api/platform/auth", tags=["Autenticación de plataforma"])


async def _issue(principal: PlatformPrincipal, response: Response, *, cookies: bool = True) -> PlatformTokenResponse:
    await auth_state_ready()
    access, refresh = platform_token_pair(principal)
    if cookies:
        PLATFORM_COOKIES.set(response, refresh, secrets.token_urlsafe(32))
    return PlatformTokenResponse(access_token=access, expires_in=get_settings().ACCESS_TOKEN_EXPIRE_MINUTES * 60)


@router.post("/login", response_model=PlatformTokenResponse)
async def login(data: ScopedLogin, request: Request, response: Response) -> PlatformTokenResponse:
    await rate_limit_login(request, f"platform:{data.email}")
    principal = await platform_login(data.email, data.password)
    set_platform_actor(principal.account_id, "password")
    return await _issue(principal, response)


@router.post("/refresh", response_model=PlatformTokenResponse)
async def refresh(request: Request, response: Response, body: ScopedRefresh | None = None) -> PlatformTokenResponse:
    cookie = request.cookies.get(PLATFORM_COOKIES.refresh_name)
    token = cookie or (body.refresh_token if body else None)
    if not token:
        raise invalid_token()
    if cookie:
        PLATFORM_COOKIES.verify_csrf(request)
    claims = await verify_platform_token(token, "refresh")
    principal = await resolve_platform_principal(claims)
    await revoke_scoped_token(claims, consume=True)
    set_platform_actor(principal.account_id, "refresh_token")
    return await _issue(principal, response, cookies=bool(cookie))


@router.get("/me", response_model=PlatformProfile)
async def me(principal: PlatformPrincipal = Depends(get_platform_principal)) -> PlatformProfile:
    return PlatformProfile(id=principal.account_id, email=principal.email, full_name=principal.full_name)


@router.post("/logout")
async def logout(
    request: Request, response: Response, body: ScopedRefresh | None = None,
    claims: PlatformClaims = Depends(get_platform_claims),
) -> dict:
    raw_refresh = request.cookies.get(PLATFORM_COOKIES.refresh_name) or (body.refresh_token if body else None)
    await revoke_logout_credentials(claims, raw_refresh)
    set_platform_actor(claims.sub, "verified_token")
    PLATFORM_COOKIES.clear(response)
    return {"message": "Sesión de plataforma cerrada"}
