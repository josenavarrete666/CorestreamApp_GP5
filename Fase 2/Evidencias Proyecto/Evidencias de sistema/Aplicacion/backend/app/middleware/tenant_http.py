"""Adaptación HTTP candidata: una sesión compartida, referencias y errores seguros.

Solo la factory candidata instala estas dependencias. Los routers y su RBAC se
reutilizan sin habilitar una sesión irrestricta ni modificar el arranque legacy.
"""

import hashlib
from collections.abc import AsyncGenerator
from typing import Any, cast
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.audit import set_actor, set_client
from app.database import get_db, get_engine
from app.models import (
    Application,
    Document,
    Epic,
    Incident,
    Invitation,
    Meeting,
    Notification,
    Role,
    Subtask,
    Team,
    TeamMember,
    Ticket,
    User,
    UserDevice,
)
from app.plans import has_feature
from app.routers import documents, invitations
from app.services.storage import LocalStorage, get_storage
from app.services.tenant_auth_service import (
    get_business_user,
    invalid_token,
    resolve_business_principal,
    security,
    suspended_client,
    verify_business_token,
)
from app.services.tenant_runtime import load_client
from app.tenancy import (
    BusinessPrincipal,
    BusinessSession,
    ClientContext,
    InvitationPrincipal,
    InvitationSession,
    TenantBoundaryError,
)
from app.tenancy_schema import Client

REFERENCES: dict[str, Any] = {
    "app_id": Application, "application_id": Application,
    "epic_id": Epic, "new_epic_id": Epic,
    "team_id": Team, "member_id": TeamMember,
    "user_id": User, "userId": User, "assignee_id": User, "assigned_to_id": User, "to_user_id": User,
    "owner_id": User,
    "ticket_id": Ticket, "linked_ticket_id": Ticket,
    "subtask_id": Subtask, "subtask_ids": Subtask,
    "meeting_id": Meeting, "incident_id": Incident,
    "notification_id": Notification, "notification_ids": Notification,
    "invitation_id": Invitation,
    "doc_id": Document, "device_id": UserDevice,
    "epicId": Epic, "ticketId": Ticket,
}
STORAGE_CAPABILITIES = {documents.local_storage_put: "storage-put", documents.local_storage_get: "storage-get"}


async def _invitation_principal(token: str) -> InvitationPrincipal:
    table, clients, roles = Invitation.__table__, Client.__table__, Role.__table__
    statement = select(table.c.id, table.c.email, roles.c.id.label("role_id"),
                       clients.c.id.label("client_id"), clients.c.name, clients.c.code,
                       clients.c.status, clients.c.auth_version, clients.c.plan,
                       clients.c.google_sso_enabled).select_from(
        table.join(clients, table.c.client_id == clients.c.id).join(roles, table.c.role == roles.c.name),
    ).where(table.c.token_hash == hashlib.sha256(token.encode()).hexdigest())
    async with get_engine().connect() as connection:
        row = (await connection.execute(statement)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Recurso no encontrado")
    if row["status"] != "ACTIVE":
        raise suspended_client()
    return InvitationPrincipal(row["id"], ClientContext(row["client_id"], row["auth_version"], row["code"],
                                                       row["name"], row["plan"],
                                                       google_sso_enabled=row["google_sso_enabled"]),
                               row["email"], row["role_id"])


async def http_principal(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> BusinessPrincipal | InvitationPrincipal | None:
    endpoint = request.scope.get("endpoint")
    if endpoint in STORAGE_CAPABILITIES:
        await _verify_storage_capability(request.path_params["token"], STORAGE_CAPABILITIES[endpoint])
        return None
    if endpoint in {invitations.get_invitation, invitations.accept_invitation}:
        principal = await _invitation_principal(request.path_params["token"])
        set_client(principal.client_id)
        return principal
    if credentials is None:
        raise invalid_token()
    verified = await resolve_business_principal(await verify_business_token(credentials.credentials))
    set_actor(verified.user_id, verified.role, "resolved_user", client_id=verified.client_id)
    return verified


async def _verify_storage_capability(token: str, kind: str) -> None:
    """URL local firmada: exige empresa activa y misma versión; no da acceso a filas."""
    if not isinstance(get_storage(), LocalStorage):
        return  # El handler responde 404 con GCS.
    denied = HTTPException(403, "URL inválida o expirada")
    claims = LocalStorage.read_token(token, kind)
    if not claims or not claims.get("cid"):
        raise denied  # Incluye tokens anteriores a la transición multiempresa.
    client_id = _uuid(claims["cid"])
    if kind == "storage-put" and not str(claims["key"]).startswith(f"clients/{client_id}/"):
        raise denied
    loaded = await load_client(client_id)
    if loaded is None:
        raise denied
    context, state = loaded
    if state != "ACTIVE":
        raise suspended_client()
    if context.auth_version != claims.get("ver"):
        raise denied
    set_client(client_id)


class FeatureNotInPlan(Exception):
    def __init__(self, feature: str):
        self.feature = feature


def require_feature(feature: str):
    """TRV-02: bandera de un grupo de rutas; se evalúa antes de resolver referencias."""

    async def check(principal: BusinessPrincipal | InvitationPrincipal | None = Depends(http_principal)) -> None:
        # Capacidades opacas (URL firmada, invitación) ya fueron autorizadas por su token.
        if isinstance(principal, BusinessPrincipal) and not has_feature(principal.client.plan, feature):
            raise FeatureNotInPlan(feature)

    check.feature = feature  # type: ignore[attr-defined]
    return check


async def http_db(
    request: Request,
    principal: BusinessPrincipal | InvitationPrincipal | None = Depends(http_principal),
) -> AsyncGenerator[AsyncSession | None, None]:
    if principal is None:  # Capacidad de almacenamiento: no abre sesión de datos.
        yield None
        return
    # Solo una alta autorizada puede observar el conflicto de email. Resolver el
    # bool antes de tomar conexión empresarial conserva el pool de tamaño uno.
    endpoint = request.scope.get("endpoint")
    is_user_creation = (getattr(endpoint, "__module__", None) == "app.routers.users"
                        and getattr(endpoint, "__name__", None) == "create_user")
    if isinstance(principal, BusinessPrincipal) and (is_user_creation or endpoint is invitations.create_invitation):
        try:
            body = await request.json()
        except ValueError:
            body = None
        if isinstance(body, dict) and "client_id" not in body:
            authorized = principal.role == "ADMIN" or (
                endpoint is invitations.create_invitation and principal.role == "TEAM_LEADER"
                and body.get("role") == "DEVELOPER"
            )
            email = body.get("email")
            if authorized and isinstance(email, str) and await _email_exists(email):
                raise HTTPException(409, "Ya existe una cuenta con ese correo")
    session_class = BusinessSession if isinstance(principal, BusinessPrincipal) else InvitationSession
    factory = async_sessionmaker(get_engine(), sync_session_class=session_class, expire_on_commit=False, autoflush=False)
    async with factory(principal=principal) as session:
        yield session


async def http_user(db: AsyncSession = Depends(get_db)) -> User:
    principal = cast(BusinessSession, db.sync_session).principal
    if not isinstance(principal, BusinessPrincipal):
        raise invalid_token()
    return await get_business_user(principal, db)


async def _email_exists(email: str) -> bool:
    """Excepción de unicidad global: devuelve solo un bool para altas concretas."""
    users = User.__table__
    async with get_engine().connect() as connection:
        return (await connection.execute(select(users.c.id).where(
            users.c.email == email.strip().lower(),
        ))).first() is not None


def _uuid(value: object) -> UUID:
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(422, "Identificador inválido") from exc


async def validate_references(request: Request, db: AsyncSession | None = Depends(get_db)) -> None:
    """Resolver todos los UUID del contrato antes de mutar o producir efectos."""
    if db is None:
        return  # El stream de bytes de una capacidad no se consume aquí.
    body = None
    if request.headers.get("content-type", "").split(";", 1)[0] == "application/json":
        try:
            body = await request.json()
        except ValueError:
            pass  # FastAPI conserva la validación JSON del endpoint.
    body = body if isinstance(body, dict) else {}
    if "client_id" in body:
        raise HTTPException(422, [{"loc": ["body", "client_id"], "msg": "Campo no permitido", "type": "extra_forbidden"}])
    for key, value in request.path_params.items():
        if key in REFERENCES and key in body and body[key] is not None and _uuid(body[key]) != _uuid(value):
            raise HTTPException(422, "El recurso del body debe coincidir con el path")
    for source in (request.path_params, request.query_params, body):
        for key, value in source.items():
            model = REFERENCES.get(key)
            if model is None or value is None:
                continue
            values = value if isinstance(value, list) else [value]
            ids = {_uuid(item) for item in values}
            if len(ids) != len(values):
                raise HTTPException(422, "Identificadores duplicados")
            statement = select(model.id).where(model.id.in_(ids))
            if model is Subtask and "ticket_id" in request.path_params:
                statement = statement.where(Subtask.ticket_id == _uuid(request.path_params["ticket_id"]))
            if model is TeamMember and "team_id" in request.path_params:
                statement = statement.where(TeamMember.team_id == _uuid(request.path_params["team_id"]))
            found = set((await db.scalars(statement)).all())
            if found != ids:
                raise HTTPException(404, "Recurso no encontrado")


def _database_failure(exc: BaseException) -> BaseException | None:
    seen: set[int] = set()
    while id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, (SQLAlchemyError, TenantBoundaryError)):
            return exc
        cause = exc.__cause__ or exc.__context__
        if cause is None:
            return None
        exc = cause
    return None


async def http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    failure = _database_failure(exc)
    if failure is not None:
        return JSONResponse(status_code=409 if isinstance(failure, IntegrityError) else 500,
                            content={"detail": "Conflicto de datos" if isinstance(failure, IntegrityError)
                                     else "No se pudo completar la operación"})
    return JSONResponse(status_code=exc.status_code, headers=exc.headers,
                        content={"detail": "Recurso no encontrado" if exc.status_code == 404 else exc.detail})


async def database_error(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=409 if isinstance(exc, IntegrityError) else 500,
                        content={"detail": "Conflicto de datos" if isinstance(exc, IntegrityError)
                                 else "No se pudo completar la operación"})
