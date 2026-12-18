"""Sesión empresarial candidata. Registro en el arranque normal pendiente de TRV-01.4/5."""

import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit, mark_partial, set_actor
from app.config import get_settings
from app.middleware.auth_cookies import BUSINESS_COOKIES
from app.middleware.rate_limit import rate_limit_login, rate_limit_password_reset_request
from app.models import User
from app.plans import plan_features, retention_days
from app.redis_client import create_tenant_ws_ticket
from app.schemas.tenancy import (
    BusinessClaims,
    BusinessTokenResponse,
    BusinessUserResponse,
    ClientPlan,
    ClientSummary,
    GoogleCredential,
    GoogleLink,
    MfaEnrollment,
    MfaRequired,
    MfaVerification,
    ScopedLogin,
    ScopedLogout,
    ScopedPasswordChange,
    ScopedRefresh,
    ScopedResetConfirm,
    ScopedResetRequest,
    ScopedUserUpdate,
    SecurityPolicy,
    SecuritySettings,
)
from app.schemas.user import UserResponse
from app.services.auth_service import AuthService
from app.services.device_service import deactivate_device
from app.services.tenant_auth_service import (
    AuthStateError,
    auth_state_ready,
    business_google_login,
    business_login,
    business_token_pair,
    confirm_business_password_reset,
    get_business_claims,
    get_business_db,
    get_business_principal,
    get_business_user,
    invalid_token,
    request_business_password_reset,
    resolve_business_principal,
    revoke_logout_credentials,
    revoke_scoped_token,
    save_security_policy,
    verify_business_token,
)
from app.services.tenant_google_auth import verify_google_credential
from app.services.tenant_second_factor import finish_second_factor, mfa_cipher, start_second_factor
from app.tenancy import BusinessPrincipal, business_session_maker

router = APIRouter(prefix="/api/auth", tags=["Autenticación empresarial"])
logger = logging.getLogger(__name__)


async def _issue(principal: BusinessPrincipal, response: Response, *, cookies: bool = True,
                 mfa_verified: bool = False) -> BusinessTokenResponse:
    await auth_state_ready()
    async with business_session_maker()(principal=principal) as db:
        user = await db.get(User, principal.user_id)
        if user is None or not user.is_active or ((principal.client.mfa_required or user.mfa_secret) and not mfa_verified):
            raise invalid_token()
        must_change = user.must_change_password
    response.headers["Cache-Control"] = "no-store"
    access, refresh = business_token_pair(principal, mfa_verified=mfa_verified)
    if cookies:
        BUSINESS_COOKIES.set(response, refresh, secrets.token_urlsafe(32))
    return BusinessTokenResponse(access_token=access, client_id=principal.client_id,
                                 expires_in=get_settings().ACCESS_TOKEN_EXPIRE_MINUTES * 60,
                                 must_change_password=must_change)


def _profile(user: User, principal: BusinessPrincipal) -> BusinessUserResponse:
    return BusinessUserResponse(**UserResponse.model_validate(user).model_dump(),
                                client_id=principal.client_id,
                                client=ClientSummary(id=principal.client_id, code=principal.client.code,
                                                     name=principal.client.name),
                                # model_validate rechaza un plan ausente o desconocido en vez de ocultarlo.
                                plan=ClientPlan.model_validate({"code": principal.client.plan,
                                                                "features": sorted(plan_features(principal.client.plan)),
                                                                "audit_retention_days": retention_days(principal.client.plan)}))


async def _start_login(
    principal: BusinessPrincipal, response: Response, *,
    google: bool = False, verified_password_hash: str | None = None,
) -> BusinessTokenResponse | MfaRequired:
    challenge = await start_second_factor(principal, google=google, verified_password_hash=verified_password_hash)
    if challenge is None:
        return await _issue(principal, response)
    BUSINESS_COOKIES.clear(response)
    response.headers["Cache-Control"] = "no-store"
    response.status_code = 202
    return challenge


@router.post("/login", responses={202: {"model": MfaRequired}})
async def login(data: ScopedLogin, request: Request, response: Response) -> BusinessTokenResponse | MfaRequired:
    await rate_limit_login(request, data.email)
    principal, password_hash = await business_login(data.email, data.password)
    set_actor(principal.user_id, principal.role, "password", client_id=principal.client_id)
    return await _start_login(principal, response, verified_password_hash=password_hash)


@router.post("/mfa/verify")
async def verify_mfa(data: MfaVerification, request: Request, response: Response) -> BusinessTokenResponse:
    principal = await finish_second_factor(data, request)
    set_actor(principal.user_id, principal.role, "resolved_user", client_id=principal.client_id)
    return await _issue(principal, response, mfa_verified=True)


@router.post("/mfa/enroll")
async def begin_mfa_enrollment(
    data: MfaEnrollment, request: Request, response: Response,
    principal: BusinessPrincipal = Depends(get_business_principal),
) -> MfaRequired:
    async with business_session_maker()(principal=principal) as db:
        user = await db.get(User, principal.user_id)
        if user is None or not user.is_active or user.must_change_password:
            raise invalid_token()
        await rate_limit_login(request, user.email)
        password_hash = user.hashed_password
        if not AuthService.verify_password(data.password, password_hash):
            raise HTTPException(403, "Contraseña incorrecta")
    try:
        challenge = await start_second_factor(principal, verified_password_hash=password_hash,
                                              enrollment=True)
    except AuthStateError as exc:
        if exc.status_code == 401:
            raise AuthStateError(400, exc.detail, exc.code) from exc
        raise
    assert challenge is not None
    response.headers["Cache-Control"] = "no-store"
    return challenge


@router.post("/mfa/enroll/verify")
async def confirm_mfa_enrollment(
    data: MfaVerification, request: Request, response: Response,
    principal: BusinessPrincipal = Depends(get_business_principal),
) -> BusinessTokenResponse:
    try:
        principal = await finish_second_factor(data, request, enrollment=principal)
    except AuthStateError as exc:
        if exc.status_code == 401:
            raise AuthStateError(400, exc.detail, exc.code) from exc
        raise
    emit("auth.mfa_enrolled", "success", kind="mutation", resource_type="users",
         resource_id=principal.user_id, persistence="committed")
    return await _issue(principal, response, mfa_verified=True)


@router.post("/google", responses={202: {"model": MfaRequired}})
async def google_login(data: GoogleCredential, request: Request, response: Response) -> BusinessTokenResponse | MfaRequired:
    await rate_limit_login(request)
    subject, _ = await verify_google_credential(data.id_token)
    principal = await business_google_login(subject)
    set_actor(principal.user_id, principal.role, "resolved_user", client_id=principal.client_id)
    return await _start_login(principal, response, google=True)


@router.post("/google/link", status_code=204)
async def link_google(
    data: GoogleLink, request: Request,
    principal: BusinessPrincipal = Depends(get_business_principal),
) -> None:
    if not principal.client.google_sso_enabled:
        raise HTTPException(403, "Acceso con Google deshabilitado para esta empresa")
    async with business_session_maker()(principal=principal) as db:
        user = await db.get(User, principal.user_id, with_for_update=True)
        if user is None or not user.is_active or user.must_change_password:
            raise invalid_token()
        await rate_limit_login(request, user.email)
        if not AuthService.verify_password(data.password, user.hashed_password):
            raise HTTPException(403, "Contraseña incorrecta")
        subject, email = await verify_google_credential(data.id_token)
        if email != user.email.strip().lower():
            raise HTTPException(409, "Usa la cuenta Google con el correo de tu cuenta CoreStream")
        if user.google_subject and user.google_subject != subject:
            raise HTTPException(409, "Ya existe un vínculo con otra cuenta Google")
        user.google_subject = subject
        try:
            await db.commit()
        except IntegrityError as exc:
            raise HTTPException(409, "La cuenta Google ya está vinculada") from exc


@router.get("/security")
async def security_settings(
    principal: BusinessPrincipal = Depends(get_business_principal),
    user: User = Depends(get_business_user),
) -> SecuritySettings:
    return SecuritySettings(mfa_required=principal.client.mfa_required,
                            mfa_enrolled=bool(user.mfa_secret),
                            google_available=bool(get_settings().GOOGLE_SSO_PROJECT_ID),
                            google_sso_enabled=principal.client.google_sso_enabled,
                            google_linked=bool(user.google_subject))


@router.put("/security")
async def update_security_policy(
    data: SecurityPolicy,
    principal: BusinessPrincipal = Depends(get_business_principal),
) -> SecurityPolicy:
    if principal.role != "ADMIN":
        raise HTTPException(403, "Solo el administrador de la empresa puede cambiar la política")
    if data.mfa_required:
        mfa_cipher()
    if data.google_sso_enabled and not get_settings().GOOGLE_SSO_PROJECT_ID:
        raise HTTPException(409, "Configura el proyecto de Firebase Authentication primero")
    if await save_security_policy(principal, data):
        emit("auth.security_policy_changed", "success", kind="mutation", resource_type="clients",
             resource_id=principal.client_id, persistence="committed",
             changed_fields=["mfa_required", "google_sso_enabled"])
    return data


@router.post("/refresh", response_model=BusinessTokenResponse)
async def refresh(request: Request, response: Response, body: ScopedRefresh | None = None) -> BusinessTokenResponse:
    cookie = request.cookies.get(BUSINESS_COOKIES.refresh_name)
    token = cookie or (body.refresh_token if body else None)
    if not token:
        raise invalid_token()
    if cookie:
        BUSINESS_COOKIES.verify_csrf(request)
    claims = await verify_business_token(token, "refresh")
    principal = await resolve_business_principal(claims)
    await revoke_scoped_token(claims, consume=True)
    set_actor(principal.user_id, principal.role, "resolved_user", client_id=principal.client_id)
    emit("auth.refresh_revoke", "success", resource_type="users", resource_id=principal.user_id,
         refresh_revoked=True)
    return await _issue(principal, response, cookies=bool(cookie), mfa_verified=claims.mfa_verified)


@router.post("/logout")
async def logout(
    request: Request, response: Response, body: ScopedLogout | None = None,
    claims: BusinessClaims = Depends(get_business_claims),
) -> dict:
    raw_refresh = request.cookies.get(BUSINESS_COOKIES.refresh_name) or (body.refresh_token if body else None)
    await revoke_logout_credentials(claims, raw_refresh)
    set_actor(claims.sub, claims.role, "verified_token", client_id=claims.client_id)
    emit("auth.access_revoke", "success", resource_type="users", resource_id=claims.sub, access_revoked=True)
    device_deactivated = False
    if body and body.fcm_token:
        try:
            principal = await resolve_business_principal(claims)
            async with business_session_maker()(principal=principal) as db:
                device_deactivated = await deactivate_device(db, user_id=principal.user_id, token=body.fcm_token)
                await db.commit()
        except Exception as exc:
            mark_partial()
            logger.error("Baja push parcial en logout: %s", type(exc).__name__)
    BUSINESS_COOKIES.clear(response)
    return {"message": "Sesión cerrada", "device_deactivated": device_deactivated}


@router.post("/ws-ticket")
async def get_ws_ticket(principal: BusinessPrincipal = Depends(get_business_principal)) -> dict:
    """Capacidad WS de un uso con usuario, empresa y versión verificados."""
    try:
        ticket = await create_tenant_ws_ticket(principal.user_id, principal.client_id, principal.client.auth_version)
    except Exception as exc:
        raise AuthStateError(503, "Estado de sesión no disponible", "AUTH_STATE_UNAVAILABLE") from exc
    return {"ticket": ticket}


@router.get("/me", response_model=BusinessUserResponse)
async def me(
    principal: BusinessPrincipal = Depends(get_business_principal),
    user: User = Depends(get_business_user),
) -> BusinessUserResponse:
    return _profile(user, principal)


@router.put("/me", response_model=BusinessUserResponse)
async def update_me(
    data: ScopedUserUpdate,
    principal: BusinessPrincipal = Depends(get_business_principal),
    user: User = Depends(get_business_user),
    db: AsyncSession = Depends(get_business_db),
) -> BusinessUserResponse:
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(user, key, value)
    await db.commit()
    return _profile(user, principal)


@router.post("/change-password")
async def change_password(
    data: ScopedPasswordChange, user: User = Depends(get_business_user),
    db: AsyncSession = Depends(get_business_db),
) -> dict:
    await AuthService.change_password(db, str(user.id), data.old_password, data.new_password)
    return {"message": "Contraseña actualizada exitosamente"}


@router.post("/password-reset/request")
async def request_password_reset(data: ScopedResetRequest, request: Request) -> dict:
    await rate_limit_password_reset_request(request, data.email)
    await request_business_password_reset(data.email)
    emit("auth.password_reset_request", "accepted")
    return {"message": "Si el correo existe, se envió un enlace para restablecer la contraseña"}


@router.post("/password-reset/confirm")
async def confirm_password_reset(data: ScopedResetConfirm) -> dict:
    await confirm_business_password_reset(data.token, data.new_password)
    return {"message": "Contraseña actualizada. Ya puedes iniciar sesión"}
