"""
Router de Invitaciones (plan 3.7).

Sustituye al registro público, que dejaba crear una cuenta activa a
cualquiera con solo un correo y una contraseña — inaceptable para un SaaS
interno bajo un dominio público. Un ADMIN genera un enlace de invitación con
un rol y un correo destino; el invitado lo usa una sola vez para crear su
cuenta con la contraseña que él elija.

Además del enlace que ve el admin en la UI (y puede copiar a mano como
fallback), si hay SMTP configurado (ver app/services/email_service.py) se le
manda automáticamente por correo al invitado.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit
from app.config import get_settings
from app.database import get_db
from app.middleware.auth import require_role
from app.middleware.rate_limit import rate_limit_invitation_create, rate_limit_invitation_token
from app.models import Invitation, Role, User, UserRole
from app.schemas import (
    InvitationAccept,
    InvitationCreate,
    InvitationInfo,
    InvitationListItem,
    InvitationResendResponse,
    InvitationResponse,
)
from app.services.auth_service import AuthService
from app.services.email_service import build_app_url, send_invitation_email
from app.services.tenant_google_auth import verify_google_credential
from app.tenancy import InvitationPrincipal

router = APIRouter(prefix="/api/invitations", tags=["Invitaciones"])

INVITATION_TTL_DAYS = 7
CANCELLED_TOKEN_PREFIX = "cancelled:"


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _company_name(db: AsyncSession) -> str | None:
    """Nombre de la empresa de la sesión; None en una instalación sin multiempresa."""
    principal = getattr(db.sync_session, "principal", None)
    return getattr(getattr(principal, "client", None), "name", None)


def _google_allowed(db: AsyncSession) -> bool:
    principal = getattr(db.sync_session, "principal", None)
    return (isinstance(principal, InvitationPrincipal)
            and principal.client.google_sso_enabled
            and bool(get_settings().GOOGLE_SSO_PROJECT_ID))


@router.post(
    "/",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear invitación",
    description=(
        "Genera un enlace de invitación de un solo uso y lo envía por correo. "
        "Solo el ADMIN invita, con cualquier rol; la empresa de la invitación "
        "es la del ADMIN."
    ),
)
async def create_invitation(
    data: InvitationCreate,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMIN])),
    db: AsyncSession = Depends(get_db),
) -> InvitationResponse:
    await rate_limit_invitation_create(request, current_user.id)
    email = data.email.lower().strip()

    existing_user = await db.execute(select(User).where(User.email == email))
    if existing_user.scalars().first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una cuenta con ese correo",
        )

    # One pending, non-expired invitation per email, not several piling up.
    pending = await db.execute(
        select(Invitation).where(
            Invitation.email == email,
            Invitation.used_at.is_(None),
        )
    )
    for inv in pending.scalars().all():
        if not inv.is_expired:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya hay una invitación pendiente para ese correo",
            )

    raw_token = secrets.token_urlsafe(32)
    invitation = Invitation(
        email=email,
        token_hash=_hash_token(raw_token),
        role=data.role,
        expires_at=datetime.now(timezone.utc) + timedelta(days=INVITATION_TTL_DAYS),
        created_by_id=current_user.id,
    )
    db.add(invitation)
    await db.commit()
    await db.refresh(invitation)
    emit("invitation.create", "success", resource_type="invitations", resource_id=invitation.id)

    invite_url = build_app_url(f"/#/invite/{raw_token}")
    email_sent = await send_invitation_email(
        to_email=email, role=data.role, invite_url=invite_url,
        company_name=_company_name(db),
    )

    return InvitationResponse(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        token=raw_token,
        expires_at=invitation.expires_at,
        email_sent=email_sent,
        invite_url=invite_url,
    )


@router.get(
    "/pending",
    response_model=list[InvitationListItem],
    summary="Listar invitaciones pendientes",
    description=(
        "Invitaciones sin usar (caducadas o no) de la empresa del ADMIN. Debe "
        "declararse antes de GET /{token} para que 'pending' no se intente "
        "resolver como un token."
    ),
)
async def list_pending_invitations(
    current_user: User = Depends(require_role([UserRole.ADMIN])),
    db: AsyncSession = Depends(get_db),
) -> list[InvitationListItem]:
    query = select(Invitation).where(Invitation.used_at.is_(None)).order_by(Invitation.created_at.desc())

    result = await db.execute(query)
    invitations = result.scalars().all()

    return [
        InvitationListItem(
            id=inv.id,
            email=inv.email,
            role=inv.role,
            created_at=inv.created_at,
            expires_at=inv.expires_at,
            is_expired=inv.is_expired,
        )
        for inv in invitations
    ]


@router.post(
    "/{invitation_id}/resend",
    response_model=InvitationResendResponse,
    summary="Reenviar el correo de invitación",
    description=(
        "Pensado para invitaciones creadas antes de que existiera el envío "
        "por SMTP (plan de correo, ver email_service.py), o para las que "
        "caducaron sin que el invitado llegara a usarlas: emite un token "
        "nuevo (el original nunca se guarda en claro, no hay forma de "
        "reenviar el mismo enlace) y renueva la expiración a 7 días desde "
        "ahora, en vez de crear una fila de invitación duplicada."
    ),
)
async def resend_invitation(
    invitation_id: UUID,
    request: Request,
    current_user: User = Depends(require_role([UserRole.ADMIN])),
    db: AsyncSession = Depends(get_db),
) -> InvitationResendResponse:
    await rate_limit_invitation_create(request, current_user.id)
    invitation = await _lock_admin_invitation(invitation_id, db)
    if invitation.token_hash.startswith(CANCELLED_TOKEN_PREFIX):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Esta invitación fue cancelada")
    if invitation.is_used:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Esta invitación ya fue usada")

    raw_token = secrets.token_urlsafe(32)
    invitation.token_hash = _hash_token(raw_token)
    invitation.expires_at = datetime.now(timezone.utc) + timedelta(days=INVITATION_TTL_DAYS)
    await db.commit()
    await db.refresh(invitation)
    emit("invitation.resend", "success", resource_type="invitations", resource_id=invitation.id)

    invite_url = build_app_url(f"/#/invite/{raw_token}")
    email_sent = await send_invitation_email(
        to_email=invitation.email, role=invitation.role,
        invite_url=invite_url, company_name=_company_name(db),
    )

    return InvitationResendResponse(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        token=raw_token,
        expires_at=invitation.expires_at,
        email_sent=email_sent,
        invite_url=invite_url,
    )


@router.delete(
    "/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cancelar una invitación pendiente",
)
async def cancel_invitation(
    invitation_id: UUID,
    current_user: User = Depends(require_role([UserRole.ADMIN])),
    db: AsyncSession = Depends(get_db),
) -> None:
    invitation = await _lock_admin_invitation(invitation_id, db)
    if invitation.token_hash.startswith(CANCELLED_TOKEN_PREFIX):
        return
    if invitation.is_used:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Esta invitación ya fue usada")

    # Conservar el registro y cerrar la invitación con un valor que ningún token puede producir.
    invitation.token_hash = f"{CANCELLED_TOKEN_PREFIX}{invitation.id.hex}"
    invitation.used_at = datetime.now(timezone.utc)
    await db.commit()
    emit("invitation.cancel", "success", resource_type="invitations", resource_id=invitation_id)


async def _lock_admin_invitation(invitation_id: UUID, db: AsyncSession) -> Invitation:
    invitation = await db.scalar(select(Invitation).where(Invitation.id == invitation_id)
                                 .with_for_update().execution_options(populate_existing=True))
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")
    return invitation


@router.get(
    "/{token}",
    response_model=InvitationInfo,
    summary="Consultar una invitación",
    description="Sin autenticar: el invitado la usa para ver a qué se está uniendo antes de aceptar.",
)
async def get_invitation(token: str, request: Request, db: AsyncSession = Depends(get_db)) -> InvitationInfo:
    await rate_limit_invitation_token(request, _hash_token(token), accept=False)
    invitation = await _get_invitation_or_404(token, db)
    return InvitationInfo(
        email=invitation.email,
        role=invitation.role,
        expires_at=invitation.expires_at,
        is_expired=invitation.is_expired,
        is_used=invitation.is_used,
        company_name=_company_name(db),
        google_sso_enabled=_google_allowed(db),
    )


@router.post(
    "/{token}/accept",
    status_code=status.HTTP_201_CREATED,
    summary="Aceptar una invitación",
    description="Sin autenticar: crea la cuenta del invitado con la contraseña que él elija.",
)
async def accept_invitation(
    token: str,
    data: InvitationAccept,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    await rate_limit_invitation_token(request, _hash_token(token), accept=True)
    invitation = await _get_invitation_or_404(token, db, lock=True)

    if invitation.is_used:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Esta invitación ya fue usada")
    if invitation.is_expired:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Esta invitación ha caducado")

    existing_user = await db.execute(select(User).where(User.email == invitation.email))
    if existing_user.scalars().first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una cuenta con ese correo",
        )

    role_result = await db.execute(select(Role).where(Role.name == invitation.role))
    role = role_result.scalars().first()
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"El rol '{invitation.role}' no existe en el sistema",
        )

    new_user = User(
        email=invitation.email,
        full_name=data.full_name.strip(),
        hashed_password=AuthService.hash_password(data.password),
        role_id=role.id,
        is_active=True,
    )
    if data.google_id_token is not None:
        if not _google_allowed(db):
            raise HTTPException(403, "Acceso con Google deshabilitado para esta empresa")
        subject, email = await verify_google_credential(data.google_id_token)
        if email != invitation.email.strip().lower():
            raise HTTPException(409, "Selecciona en Google el correo que recibió la invitación")
        new_user.google_subject = subject
    db.add(new_user)

    invitation_id = invitation.id
    invitation.used_at = datetime.now(timezone.utc)

    await db.commit()
    emit("invitation.accept", "success", resource_type="invitations", resource_id=invitation_id)

    return {"message": "Cuenta creada correctamente. Ya puedes iniciar sesión."}


async def _get_invitation_or_404(token: str, db: AsyncSession, *, lock: bool = False) -> Invitation:
    statement = select(Invitation).where(Invitation.token_hash == _hash_token(token))
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    result = await db.execute(statement)
    invitation = result.scalar_one_or_none()
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")
    return invitation
