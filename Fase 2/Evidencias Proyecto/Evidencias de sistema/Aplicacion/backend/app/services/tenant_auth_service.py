"""Autenticación candidata y excepciones de identidad acotadas de TRV-01.3.

Solo estos resolutores consultan por email global o por sujeto/empresa verificados.
No devuelven sesiones irrestrictas a los routers. Revocación y consumo de refresh
usan Redis real, con namespace por entorno/audiencia y rechazo ante indisponibilidad.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import AsyncGenerator, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import ValidationError
from sqlalchemy import Table, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.audit import set_actor, set_platform_actor
from app.config import get_settings
from app.database import get_engine
from app.middleware.auth import _normalize_role_value, create_access_token, create_refresh_token
from app.models import PasswordResetToken, Role, User
from app.redis_client import get_redis
from app.schemas.tenancy import BusinessClaims, PlatformClaims, SecurityPolicy
from app.services.auth_service import AuthService
from app.services.email_service import build_app_url, send_password_reset_email
from app.tenancy import (
    BUSINESS_AUDIENCE,
    PLATFORM_AUDIENCE,
    BusinessPrincipal,
    ClientContext,
    PlatformPrincipal,
    business_session_maker,
)
from app.tenancy_schema import Client, PlatformAccount

security = HTTPBearer(auto_error=False)


class AuthStateError(HTTPException):
    def __init__(self, status_code: int, detail: str, code: str):
        super().__init__(status_code, detail)
        self.code = code


def invalid_token() -> HTTPException:
    return HTTPException(401, "No se pudo validar la identidad", headers={"WWW-Authenticate": "Bearer"})


def suspended_client() -> HTTPException:
    return AuthStateError(403, "La empresa está suspendida", "CLIENT_SUSPENDED")


def remaining_seconds(exp: int) -> int:
    return max(0, exp - int(datetime.now(timezone.utc).timestamp()))


def _key(claims: BusinessClaims | PlatformClaims) -> str:
    return f"corestream:{get_settings().ENVIRONMENT}:auth:{claims.aud}:revoked:{claims.jti}"


async def _revocation_available(claims: BusinessClaims | PlatformClaims) -> None:
    try:
        redis = await get_redis()
        revoked = await redis.exists(_key(claims))
    except Exception as exc:
        raise AuthStateError(503, "Estado de sesión no disponible", "AUTH_STATE_UNAVAILABLE") from exc
    if revoked:
        raise invalid_token()


async def auth_state_ready() -> None:
    try:
        redis = await get_redis()
        await redis.ping()
    except Exception as exc:
        raise AuthStateError(503, "Estado de sesión no disponible", "AUTH_STATE_UNAVAILABLE") from exc


async def _verify(token: str, audience: str, expected_type: str) -> BusinessClaims | PlatformClaims:
    settings = get_settings()
    try:
        decoded = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM],
                             audience=audience, options={"require_exp": True, "require_aud": True,
                                                         "require_sub": True, "require_jti": True})
        model = BusinessClaims if audience == BUSINESS_AUDIENCE else PlatformClaims
        claims = model.model_validate(decoded)
        if claims.type != expected_type:
            raise ValueError("Tipo de token distinto")
    except (JWTError, ValidationError, ValueError, TypeError) as exc:
        raise invalid_token() from exc
    await _revocation_available(claims)
    return claims


async def verify_business_token(token: str, expected_type: str = "access") -> BusinessClaims:
    claims = await _verify(token, BUSINESS_AUDIENCE, expected_type)
    if not isinstance(claims, BusinessClaims):
        raise invalid_token()
    return claims


async def verify_platform_token(token: str, expected_type: str = "access") -> PlatformClaims:
    claims = await _verify(token, PLATFORM_AUDIENCE, expected_type)
    if not isinstance(claims, PlatformClaims):
        raise invalid_token()
    return claims


async def revoke_scoped_token(claims: BusinessClaims | PlatformClaims, *, consume: bool = False) -> None:
    ttl = remaining_seconds(claims.exp)
    if ttl <= 0:
        if consume:
            raise invalid_token()
        return
    try:
        redis = await get_redis()
        created = await redis.set(_key(claims), "1", ex=ttl, nx=consume)
    except Exception as exc:
        raise AuthStateError(503, "Estado de sesión no disponible", "AUTH_STATE_UNAVAILABLE") from exc
    if consume and not created:
        raise invalid_token()


async def revoke_logout_credentials(
    access: BusinessClaims | PlatformClaims, raw_refresh: str | None,
) -> None:
    credentials: list[BusinessClaims | PlatformClaims] = [access]
    if raw_refresh:
        try:
            refresh = await _verify(raw_refresh, access.aud, "refresh")
            credentials.append(refresh)
        except HTTPException as exc:
            if exc.status_code != 401:
                raise
    try:
        redis = await get_redis()
        async with redis.pipeline(transaction=True) as pipeline:
            for credential in credentials:
                ttl = remaining_seconds(credential.exp)
                if ttl > 0:
                    pipeline.set(_key(credential), "1", ex=ttl)
            await pipeline.execute()
    except Exception as exc:
        raise AuthStateError(503, "Estado de sesión no disponible", "AUTH_STATE_UNAVAILABLE") from exc


def business_token_pair(principal: BusinessPrincipal, *, mfa_verified: bool = False) -> tuple[str, str]:
    data = {"sub": str(principal.user_id), "role": principal.role, "aud": BUSINESS_AUDIENCE,
            "client_id": str(principal.client_id), "client_auth_version": principal.client.auth_version,
            "mfa_verified": mfa_verified}
    return create_access_token(data), create_refresh_token(data)


def platform_token_pair(principal: PlatformPrincipal) -> tuple[str, str]:
    data = {"sub": str(principal.account_id), "aud": PLATFORM_AUDIENCE,
            "platform_auth_version": principal.auth_version}
    return create_access_token(data), create_refresh_token(data)


def _business_query():
    users, roles, clients = User.__table__, Role.__table__, Client.__table__
    return select(
        users.c.id.label("user_id"), users.c.email, users.c.hashed_password, users.c.is_active,
        users.c.must_change_password, roles.c.name.label("role"),
        clients.c.id.label("client_id"), clients.c.code, clients.c.name, clients.c.status, clients.c.auth_version,
        clients.c.plan, clients.c.mfa_required, clients.c.google_sso_enabled,
        users.c.mfa_secret.is_not(None).label("mfa_enrolled"),
    ).select_from(users.join(roles, users.c.role_id == roles.c.id).join(clients, users.c.client_id == clients.c.id))


async def _business_identity(*, email: str | None = None,
                             subject: tuple[UUID, UUID] | None = None,
                             google_subject: str | None = None) -> Any:
    users = User.__table__
    statement = _business_query()
    if email is not None:
        statement = statement.where(users.c.email == email.strip().lower())
    elif subject is not None:
        statement = statement.where(users.c.id == subject[0], users.c.client_id == subject[1])
    elif google_subject is not None:
        statement = statement.where(users.c.google_subject == google_subject, Client.google_sso_enabled.is_(True))
    else:
        raise ValueError("Resolver solo identidad por correo o sujeto/empresa verificados")
    async with get_engine().connect() as connection:
        return (await connection.execute(statement)).mappings().one_or_none()


def _business_principal(row: Any) -> BusinessPrincipal:
    return BusinessPrincipal(row["user_id"], ClientContext(row["client_id"], row["auth_version"], row["code"],
                                                         row["name"], row["plan"], row["mfa_required"],
                                                         row["google_sso_enabled"]), row["role"])


async def business_login(email: str, password: str) -> tuple[BusinessPrincipal, str]:
    row = await _business_identity(email=email)
    if row is None or not AuthService.verify_password(password, row["hashed_password"]):
        raise HTTPException(401, "Email o contraseña incorrectos", headers={"WWW-Authenticate": "Bearer"})
    if not row["is_active"]:
        raise HTTPException(403, "Cuenta desactivada")
    if row["status"] != "ACTIVE":
        raise suspended_client()
    return _business_principal(row), row["hashed_password"]


def _active_business_identity(row: Any, version: int | None = None) -> BusinessPrincipal:
    if row is None or not row["is_active"]:
        raise invalid_token()
    if row["status"] != "ACTIVE":
        raise suspended_client()
    if version is not None and row["auth_version"] != version:
        raise invalid_token()
    return _business_principal(row)  # Rol efectivo de BD, no del JWT.


async def resolve_business_principal(claims: BusinessClaims) -> BusinessPrincipal:
    row = await _business_identity(subject=(claims.sub, claims.client_id))
    principal = _active_business_identity(row, claims.client_auth_version)
    if (principal.client.mfa_required or row["mfa_enrolled"]) and not claims.mfa_verified:
        raise invalid_token()
    return principal


async def resolve_second_factor_identity(user_id: UUID, client_id: UUID, version: int) -> BusinessPrincipal:
    return _active_business_identity(await _business_identity(subject=(user_id, client_id)), version)


async def business_google_login(subject: str) -> BusinessPrincipal:
    row = await _business_identity(google_subject=subject)
    if row is None or row["must_change_password"]:
        raise HTTPException(401, "La cuenta Google no está vinculada a una cuenta habilitada")
    return _active_business_identity(row)


async def save_security_policy(principal: BusinessPrincipal, policy: SecurityPolicy) -> bool:
    users, roles = User.__table__, Role.__table__
    clients = cast(Table, Client.__table__)
    async with get_engine().begin() as connection:
        admin = (await connection.execute(select(users.c.id)
            .select_from(users.join(roles, users.c.role_id == roles.c.id))
            .where(users.c.id == principal.user_id, users.c.client_id == principal.client_id,
                   users.c.is_active.is_(True), users.c.must_change_password.is_(False),
                   roles.c.name == "ADMIN")
            .with_for_update(of=users))).scalar_one_or_none()
        if admin is None:
            raise HTTPException(403, "Solo el administrador de la empresa puede cambiar la política")
        if (policy.mfa_required, policy.google_sso_enabled) == (
                principal.client.mfa_required, principal.client.google_sso_enabled):
            return False
        result = await connection.execute(update(clients).where(
            clients.c.id == principal.client_id, clients.c.status == "ACTIVE",
            clients.c.auth_version == principal.client.auth_version,
        ).values(**policy.model_dump(), auth_version=clients.c.auth_version + 1, updated_at=func.now()))
        if result.rowcount != 1:
            raise HTTPException(409, "La política cambió. Vuelve a ingresar.")
    return True


async def ws_context_state(user_id: UUID, client_id: UUID, auth_version: int) -> str:
    """Estado vigente del sujeto de un ticket WS: active, suspended o invalid."""
    users = User.__table__
    statement = _business_query().where(users.c.id == user_id, users.c.client_id == client_id)
    async with get_engine().connect() as connection:
        row = (await connection.execute(statement)).mappings().one_or_none()
    if row is None or not row["is_active"]:
        return "invalid"
    if row["status"] != "ACTIVE":
        return "suspended"
    return "active" if row["auth_version"] == auth_version else "invalid"


async def _recovery_principal(email: str) -> BusinessPrincipal | None:
    row = await _business_identity(email=email)
    if row is None or not row["is_active"] or row["status"] != "ACTIVE":
        return None
    return _business_principal(row)


async def _reset_principal(token_hash: str) -> BusinessPrincipal:
    users, tokens = User.__table__, PasswordResetToken.__table__
    statement = _business_query().join(tokens, (tokens.c.user_id == users.c.id)
                                      & (tokens.c.client_id == users.c.client_id)).where(tokens.c.token_hash == token_hash)
    async with get_engine().connect() as connection:
        row = (await connection.execute(statement)).mappings().one_or_none()
    if row is None or not row["is_active"]:
        raise HTTPException(404, "Enlace inválido")
    if row["status"] != "ACTIVE":
        raise suspended_client()
    return _business_principal(row)


async def request_business_password_reset(email: str) -> None:
    """Excepción acotada: no devuelve una identidad/sesión a quien solo conoce email."""
    principal = await _recovery_principal(email)
    if principal is None:
        return
    raw = secrets.token_urlsafe(32)
    async with business_session_maker()(principal=principal) as db:
        db.add(PasswordResetToken(user_id=principal.user_id, token_hash=hashlib.sha256(raw.encode()).hexdigest(),
                                 expires_at=datetime.now(timezone.utc) + timedelta(minutes=60)))
        await db.commit()
    await send_password_reset_email(to_email=email, reset_url=build_app_url(f"/#/reset-password/{raw}"))


async def confirm_business_password_reset(raw: str, new_password: str) -> None:
    token_hash = hashlib.sha256(raw.encode()).hexdigest()
    principal = await _reset_principal(token_hash)
    async with business_session_maker()(principal=principal) as db:
        token = (await db.execute(select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash,
        ).with_for_update())).scalar_one_or_none()
        if token is None:
            raise HTTPException(404, "Enlace inválido")
        if token.is_used or token.is_expired:
            raise HTTPException(410, "Este enlace ya fue usado o ha caducado")
        user = await db.get(User, token.user_id)
        if user is None or not user.is_active:
            raise HTTPException(404, "Cuenta no encontrada")
        user.hashed_password = AuthService.hash_password(new_password)
        user.must_change_password = False
        token.used_at = datetime.now(timezone.utc)
        set_actor(principal.user_id, principal.role, "password_reset", client_id=principal.client_id)
        await db.commit()


async def _platform_identity(*, email: str | None = None, claims: PlatformClaims | None = None) -> Any:
    accounts = PlatformAccount.__table__
    statement = select(accounts)
    if email is not None and claims is None:
        statement = statement.where(accounts.c.email == email.strip().lower())
    elif claims is not None and email is None:
        statement = statement.where(accounts.c.id == claims.sub)
    else:
        raise ValueError("Resolver solo cuenta de plataforma por correo o sujeto verificado")
    async with get_engine().connect() as connection:
        return (await connection.execute(statement)).mappings().one_or_none()


def _platform_principal(row: Any) -> PlatformPrincipal:
    return PlatformPrincipal(row["id"], row["auth_version"], row["email"], row["full_name"])


async def platform_login(email: str, password: str) -> PlatformPrincipal:
    row = await _platform_identity(email=email)
    if (row is None or not AuthService.verify_password(password, row["hashed_password"])
            or not row["is_active"]):
        raise invalid_token()
    return _platform_principal(row)


async def resolve_platform_principal(claims: PlatformClaims) -> PlatformPrincipal:
    row = await _platform_identity(claims=claims)
    if row is None or not row["is_active"] or row["auth_version"] != claims.platform_auth_version:
        raise invalid_token()
    return _platform_principal(row)


async def get_business_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> BusinessClaims:
    if credentials is None:
        raise invalid_token()
    return await verify_business_token(credentials.credentials)


async def get_platform_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> PlatformClaims:
    if credentials is None:
        raise invalid_token()
    return await verify_platform_token(credentials.credentials)


async def get_business_principal(claims: BusinessClaims = Depends(get_business_claims)) -> BusinessPrincipal:
    principal = await resolve_business_principal(claims)
    set_actor(principal.user_id, principal.role, "resolved_user", client_id=principal.client_id)
    return principal


async def get_platform_principal(claims: PlatformClaims = Depends(get_platform_claims)) -> PlatformPrincipal:
    principal = await resolve_platform_principal(claims)
    set_platform_actor(principal.account_id, "resolved_user")
    return principal


async def get_business_db(
    principal: BusinessPrincipal = Depends(get_business_principal),
) -> AsyncGenerator[AsyncSession, None]:
    async with business_session_maker()(principal=principal) as session:
        yield session


async def get_business_user(
    principal: BusinessPrincipal = Depends(get_business_principal),
    db: AsyncSession = Depends(get_business_db),
) -> User:
    user = (await db.execute(select(User).options(selectinload(User.role)).where(
        User.id == principal.user_id, User.is_active.is_(True),
    ))).scalar_one_or_none()
    if user is None:
        raise invalid_token()
    return user


def require_business_role(roles: Sequence[str] | str):
    required = {_normalize_role_value(role) for role in ([roles] if isinstance(roles, str) else roles)}

    async def check(user: User = Depends(get_business_user)) -> User:
        if user.role.name not in required:
            raise HTTPException(403, "Rol insuficiente para esta operación")
        return user

    return check
