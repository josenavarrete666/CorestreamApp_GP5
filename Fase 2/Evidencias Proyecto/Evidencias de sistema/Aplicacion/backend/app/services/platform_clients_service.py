"""TRV-01.6: gestión administrativa de empresas y alta inicial de su ADMIN.

Excepción privada y acotada del contrato §4.2: opera solo sobre `clients` y la
invitación inicial de la empresa destino. Para el panel, `users` solo aporta el
booleano de conflicto de correo y la señal `onboarding_status`; nunca filas.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import Table, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from app import plans
from app.audit import emit
from app.database import get_engine
from app.models import Invitation, Role, User, UserDevice
from app.redis_client import publish_message, tenant_control_channel, tenant_tickets_channel
from app.routers.invitations import INVITATION_TTL_DAYS
from app.services.email_service import build_app_url, send_invitation_email
from app.tenancy_schema import Client

clients, users, roles, invitations, devices = (cast(Table, model.__table__) for model in (
    Client, User, Role, Invitation, UserDevice))
ADMIN = "ADMIN"
CONFLICT = "No se pudo completar el alta con esos datos"


@dataclass(frozen=True)
class IssuedInvitation:
    token: str
    expires_at: datetime
    email_sent: bool


def _ready():
    return exists(select(users.c.id).select_from(users.join(roles, users.c.role_id == roles.c.id)).where(
        users.c.client_id == clients.c.id, roles.c.name == ADMIN,
    ))


def _columns():
    return (clients.c.id, clients.c.code, clients.c.name, clients.c.status, clients.c.plan, clients.c.created_at,
            clients.c.updated_at, _ready().label("ready"))


def public_client(row: Any) -> dict[str, Any]:
    return {"id": row["id"], "code": row["code"], "name": row["name"], "status": row["status"], "plan": row["plan"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "onboarding_status": "ready" if row["ready"] else "pending"}


async def _row(connection: AsyncConnection, client_id: UUID) -> Any:
    row = (await connection.execute(select(*_columns()).where(clients.c.id == client_id))).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Recurso no encontrado")
    return row


async def _lock(connection: AsyncConnection, client_id: UUID) -> Any:
    row = (await connection.execute(select(clients.c.id, clients.c.status, clients.c.auth_version).where(
        clients.c.id == client_id).with_for_update())).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Recurso no encontrado")
    return row


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _send(email: str, token: str) -> bool:
    try:
        return bool(await send_invitation_email(to_email=email, role=ADMIN, invite_url=build_app_url(f"/#/invite/{token}")))
    except Exception:
        return False  # El correo no borra la empresa creada; el enlace sigue siendo copiable.


async def list_clients(*, skip: int, limit: int, status: str | None, code: str | None,
                       search: str | None = None) -> dict[str, Any]:
    filters = []
    if status:
        filters.append(clients.c.status == status)
    if code:
        filters.append(clients.c.code == code)
    if search and (term := search.strip()):
        filters.append(clients.c.name.icontains(term, autoescape=True) |
                       clients.c.code.icontains(term, autoescape=True))
    async with get_engine().connect() as connection:
        total = await connection.scalar(select(func.count()).select_from(clients).where(*filters))
        rows = (await connection.execute(select(*_columns()).where(*filters).order_by(
            clients.c.created_at.desc(), clients.c.id).offset(skip).limit(limit))).mappings().all()
    return {"items": [public_client(row) for row in rows], "total": total or 0}


async def get_client(client_id: UUID) -> dict[str, Any]:
    async with get_engine().connect() as connection:
        return public_client(await _row(connection, client_id))


async def create_client(*, name: str, code: str, admin_email: str, plan: str,
                        operator_id: UUID) -> tuple[dict[str, Any], IssuedInvitation]:
    email = admin_email.strip().lower()
    client_id, token = uuid4(), secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=INVITATION_TTL_DAYS)
    try:
        async with get_engine().begin() as connection:
            taken = await connection.scalar(select(exists(select(users.c.id).where(users.c.email == email))))
            pending = await connection.scalar(select(exists(select(invitations.c.id).where(
                invitations.c.email == email, invitations.c.used_at.is_(None),
                invitations.c.expires_at > func.now()))))
            if taken or pending:
                raise HTTPException(409, CONFLICT)
            await connection.execute(clients.insert().values(id=client_id, code=code, name=name, plan=plan))
            await connection.execute(invitations.insert().values(
                id=uuid4(), client_id=client_id, email=email, token_hash=_hash(token), role=ADMIN,
                expires_at=expires_at, created_by_platform_id=operator_id))
            row = await _row(connection, client_id)
    except IntegrityError as exc:
        raise HTTPException(409, CONFLICT) from exc
    emit("platform.client_create", "success", kind="mutation", resource_type="clients", resource_id=client_id,
         target_client_id=client_id, persistence="committed")
    return public_client(row), IssuedInvitation(token, expires_at, await _send(email, token))


async def rename_client(client_id: UUID, *, name: str) -> dict[str, Any]:
    async with get_engine().begin() as connection:
        await _lock(connection, client_id)
        await connection.execute(update(clients).where(clients.c.id == client_id).values(name=name, updated_at=func.now()))
        row = await _row(connection, client_id)
    emit("platform.client_update", "success", kind="mutation", resource_type="clients", resource_id=client_id,
         target_client_id=client_id, persistence="committed", changed_fields=["name"])
    return public_client(row)


async def set_client_plan(client_id: UUID, plan: str) -> dict[str, Any]:
    """Idempotente. No cierra sesiones: el plan se relee en cada petición."""
    async with get_engine().begin() as connection:
        await _lock(connection, client_id)
        current = await _row(connection, client_id)
        changed = current["plan"] != plan
        hold_changed = False
        if changed:
            # TRV-08: al bajar de plan se conserva el plazo anterior durante el periodo de gracia.
            hold = (await connection.execute(select(clients.c.retention_hold_days, clients.c.retention_hold_until)
                                             .where(clients.c.id == client_id))).one()
            hold_days, hold_until = plans.retention_hold_after_change(
                current["plan"], hold.retention_hold_days, hold.retention_hold_until, plan,
                datetime.now(timezone.utc))
            hold_changed = (hold_days, hold_until) != (hold.retention_hold_days, hold.retention_hold_until)
            await connection.execute(update(clients).where(clients.c.id == client_id).values(
                plan=plan, retention_hold_days=hold_days, retention_hold_until=hold_until, updated_at=func.now()))
            current = await _row(connection, client_id)
    if changed:
        emit("platform.client_plan_change", "success", kind="mutation", resource_type="clients", resource_id=client_id,
             target_client_id=client_id, persistence="committed",
             changed_fields=["plan", "retention_hold"] if hold_changed else ["plan"])
        try:
            # Aviso best effort para que las apps abiertas relean su perfil.
            await publish_message(tenant_tickets_channel(client_id), {"type": "PLAN_CHANGED"})
        except Exception:
            emit("platform.client_plan_notice", "unknown", kind="background", resource_type="clients",
                 resource_id=client_id, target_client_id=client_id, reason="redis_unavailable")
    return public_client(current)


async def _deactivate_devices(client_id: UUID) -> int:
    async with get_engine().begin() as connection:
        result = await connection.execute(update(devices).where(
            devices.c.client_id == client_id, devices.c.is_active.is_(True),
        ).values(is_active=False, deactivated_at=func.now()))
    return int(result.rowcount or 0)


async def suspend_client(client_id: UUID) -> dict[str, Any]:
    async with get_engine().begin() as connection:
        current = await _lock(connection, client_id)
        changed = current["status"] != "SUSPENDED"
        if changed:
            await connection.execute(update(clients).where(clients.c.id == client_id).values(
                status="SUSPENDED", auth_version=current["auth_version"] + 1, updated_at=func.now()))
        row = await _row(connection, client_id)
    # Tras el commit y también al repetir: una ejecución interrumpida se completa
    # sin duplicar el cambio administrativo. La revalidación WS no depende de esto.
    deactivated = await _deactivate_devices(client_id)
    if changed:
        emit("platform.client_suspend", "success", kind="mutation", resource_type="clients", resource_id=client_id,
             target_client_id=client_id, persistence="committed")
    try:
        await publish_message(tenant_control_channel(client_id), {"type": "client_state"})
    except Exception:
        emit("platform.client_suspend_notice", "unknown", kind="background", resource_type="clients",
             resource_id=client_id, target_client_id=client_id, reason="redis_unavailable", attempt=deactivated)
    return public_client(row)


async def reactivate_client(client_id: UUID) -> dict[str, Any]:
    async with get_engine().begin() as connection:
        current = await _lock(connection, client_id)
        changed = current["status"] != "ACTIVE"
        if changed:
            # auth_version no retrocede: los JWT previos a la suspensión siguen inválidos.
            await connection.execute(update(clients).where(clients.c.id == client_id).values(
                status="ACTIVE", updated_at=func.now()))
        row = await _row(connection, client_id)
    if changed:
        emit("platform.client_reactivate", "success", kind="mutation", resource_type="clients", resource_id=client_id,
             target_client_id=client_id, persistence="committed")
    return public_client(row)


async def reissue_initial_invitation(client_id: UUID, *, operator_id: UUID) -> tuple[dict[str, Any], IssuedInvitation]:
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=INVITATION_TTL_DAYS)
    async with get_engine().begin() as connection:
        current = await _lock(connection, client_id)
        if current["status"] != "ACTIVE":
            raise HTTPException(409, "La empresa está suspendida")
        row = await _row(connection, client_id)
        if row["ready"]:
            raise HTTPException(409, "El alta inicial ya fue completada")
        invitation = (await connection.execute(select(invitations.c.id, invitations.c.email).where(
            invitations.c.client_id == client_id, invitations.c.role == ADMIN,
            invitations.c.created_by_platform_id.is_not(None), invitations.c.used_at.is_(None),
        ).order_by(invitations.c.created_at.desc()).limit(1).with_for_update())).mappings().one_or_none()
        if invitation is None:
            raise HTTPException(409, "No hay un alta inicial pendiente")
        await connection.execute(update(invitations).where(invitations.c.id == invitation["id"]).values(
            token_hash=_hash(token), expires_at=expires_at, created_by_platform_id=operator_id, updated_at=func.now()))
    emit("platform.initial_invitation_reissue", "success", kind="mutation", resource_type="clients",
         resource_id=client_id, target_client_id=client_id, persistence="committed")
    return public_client(row), IssuedInvitation(token, expires_at, await _send(invitation["email"], token))
