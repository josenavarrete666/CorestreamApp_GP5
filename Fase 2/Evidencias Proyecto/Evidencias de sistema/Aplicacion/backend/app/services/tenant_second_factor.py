"""Desafíos de un solo uso y TOTP para las cuentas empresariales."""

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request
from redis.exceptions import RedisError

from app.config import get_settings
from app.middleware.rate_limit import rate_limit_mfa
from app.models import User
from app.redis_client import get_redis
from app.schemas.tenancy import MfaRequired, MfaVerification
from app.services.tenant_auth_service import AuthStateError, resolve_second_factor_identity
from app.tenancy import BusinessPrincipal, business_session_maker

CHALLENGE_TTL = 300


def _unavailable() -> AuthStateError:
    return AuthStateError(503, "Segundo factor no disponible", "MFA_UNAVAILABLE")


def mfa_cipher() -> Fernet:
    settings = get_settings()
    key = settings.MFA_ENCRYPTION_KEY.encode()
    if not key and settings.ENVIRONMENT in {"development", "test"}:
        key = base64.urlsafe_b64encode(
            hmac.digest(settings.SECRET_KEY.encode(), b"corestream/new08/totp-key", "sha256")
        )
    try:
        return Fernet(key)
    except ValueError as exc:
        raise _unavailable() from exc


def totp_at(secret: str, counter: int, digits: int = 6) -> str:
    digest = hmac.digest(base64.b32decode(secret), struct.pack(">Q", counter), "sha1")
    offset = digest[-1] & 15
    number = struct.unpack_from(">I", digest, offset)[0] & 0x7FFFFFFF
    return str(number % 10**digits).zfill(digits)


def _challenge_key(challenge_id: str) -> str:
    return f"corestream:{get_settings().ENVIRONMENT}:mfa:challenge:{challenge_id}"


def _recovery_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


async def start_second_factor(
    principal: BusinessPrincipal, *, google: bool = False, verified_password_hash: str | None = None,
    enrollment: bool = False,
) -> MfaRequired | None:
    async with business_session_maker()(principal=principal) as db:
        user = await db.get(User, principal.user_id)
        if user is None or not user.is_active:
            raise HTTPException(401, "Cuenta no disponible")
        if verified_password_hash is not None and not hmac.compare_digest(verified_password_hash, user.hashed_password):
            raise _expired()
        existing = user.mfa_secret
        credential_version = hashlib.sha256(user.hashed_password.encode()).hexdigest()
    if enrollment and existing:
        raise HTTPException(409, "El segundo factor ya está configurado")
    if not (enrollment or principal.client.mfa_required or existing):
        return None
    cipher = mfa_cipher()
    setup = base64.b32encode(secrets.token_bytes(20)).decode() if not existing else None
    recovery = secrets.token_urlsafe(24) if setup else None
    raw = json.dumps({
        "user": str(principal.user_id),
        "client": str(principal.client_id),
        "version": principal.client.auth_version,
        "credential_version": credential_version,
        "setup": cipher.encrypt(setup.encode()).decode() if setup else None,
        "recovery": _recovery_hash(recovery) if recovery else None,
        "google": google,
        "enrollment": enrollment,
    })
    challenge_id = secrets.token_urlsafe(32)
    try:
        await (await get_redis()).set(_challenge_key(challenge_id), raw, ex=CHALLENGE_TTL)
    except (RedisError, RuntimeError) as exc:
        raise _unavailable() from exc
    return MfaRequired(challenge_id=challenge_id, setup_key=setup, recovery_code=recovery)


def _expired() -> AuthStateError:
    return AuthStateError(401, "El desafío venció. Vuelve a ingresar.", "MFA_EXPIRED")


async def finish_second_factor(
    data: MfaVerification, request: Request, *, enrollment: BusinessPrincipal | None = None,
) -> BusinessPrincipal:
    key = _challenge_key(data.challenge_id)
    try:
        redis = await get_redis()
        raw = await redis.get(key)
    except (RedisError, RuntimeError) as exc:
        raise _unavailable() from exc
    if not raw:
        raise _expired()
    challenge = json.loads(raw)
    user_id = UUID(challenge["user"])
    client_id = UUID(challenge["client"])
    if bool(challenge.get("enrollment")) != (enrollment is not None):
        raise _expired()
    if enrollment and (user_id != enrollment.user_id or client_id != enrollment.client_id):
        raise _expired()
    await rate_limit_mfa(request, user_id)
    try:
        principal = await resolve_second_factor_identity(user_id, client_id, challenge["version"])
    except HTTPException as exc:
        if exc.status_code == 401:
            raise _expired() from exc
        raise
    if challenge["google"] and not principal.client.google_sso_enabled:
        raise _expired()

    async with business_session_maker()(principal=principal) as db:
        user = await db.get(User, user_id, with_for_update=True)
        if user is None or not user.is_active:
            raise _expired()
        credential_version = hashlib.sha256(user.hashed_password.encode()).hexdigest()
        if not hmac.compare_digest(challenge.get("credential_version", ""), credential_version):
            raise _expired()
        setup = challenge["setup"]
        encrypted = setup or user.mfa_secret
        if encrypted is None or (setup and user.mfa_secret):
            raise _expired()
        try:
            secret = mfa_cipher().decrypt(encrypted.encode()).decode()
        except InvalidToken as exc:
            raise _unavailable() from exc

        code = data.code.strip()
        current = int(time.time()) // 30
        last = user.mfa_last_counter if user.mfa_last_counter is not None else -1
        counter = next(
            (step for step in (current, current - 1, current + 1)
             if step > last and code.isascii() and code.isdigit() and hmac.compare_digest(totp_at(secret, step), code)),
            None,
        )
        recovered = bool(not setup and user.mfa_recovery_hash
                         and hmac.compare_digest(_recovery_hash(code), user.mfa_recovery_hash))
        if counter is None and not recovered:
            raise AuthStateError(401, "Código incorrecto o ya usado", "MFA_INVALID_CODE")
        try:
            if not await redis.getdel(key):
                raise _expired()
        except RedisError as exc:
            raise _unavailable() from exc
        if setup:
            user.mfa_secret = setup
            user.mfa_recovery_hash = challenge["recovery"]
        if recovered:
            user.mfa_recovery_hash = None
        if counter is not None:
            user.mfa_last_counter = counter
        await db.commit()
    return principal
