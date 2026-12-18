"""Principales inmutables y sesiones limitadas TRV-01.3.

El mapper candidato se prepara explícitamente en un proceso dedicado; importar
este módulo no altera Base, el engine, la API legacy ni sus sesiones. SQL Core,
textual y APIs bulk antiguas se rechazan en estas sesiones: sus consumidores se
adaptan expresamente en TRV-01.4, sin una opción pública para saltar el contexto.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Any, NoReturn, cast
from uuid import UUID

from sqlalchemy import Column, Table, bindparam, event, inspect, select
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import (
    InstrumentedAttribute,
    ORMExecuteState,
    RelationshipProperty,
    Session,
    with_loader_criteria,
)
from sqlalchemy.sql import visitors
from sqlalchemy.sql.elements import BindParameter, ClauseElement, ColumnClause, TextClause
from sqlalchemy.sql.selectable import CTE, Alias, ScalarSelect, Select, Subquery

from app.models import Base, Invitation, User
from app.tenancy_schema import TENANT_TABLES, new08_user_columns

BUSINESS_AUDIENCE = "corestream-business"
PLATFORM_AUDIENCE = "corestream-platform"
BUSINESS_ROLES = frozenset({"ADMIN", "TEAM_LEADER", "DEVELOPER"})
_CONTEXT_BIND = "_corestream_client_context"
_models: tuple[Any, ...] = ()


class TenantBoundaryError(RuntimeError):
    """Operación sin contexto/coherencia o forma de SQL aún no admitida."""


@dataclass(frozen=True, slots=True)
class ClientContext:
    id: UUID
    auth_version: int
    code: str
    name: str
    plan: str | None = None  # Sin plan conocido no se habilita ninguna función.
    mfa_required: bool = False
    google_sso_enabled: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID) or not self.id.int:
            raise TenantBoundaryError("Empresa explícita requerida")
        if type(self.auth_version) is not int or self.auth_version < 1:
            raise TenantBoundaryError("Versión empresarial inválida")


@dataclass(frozen=True, slots=True)
class BusinessPrincipal:
    user_id: UUID
    client: ClientContext
    role: str

    def __post_init__(self) -> None:
        if (not isinstance(self.user_id, UUID) or not self.user_id.int
                or not isinstance(self.client, ClientContext) or self.role not in BUSINESS_ROLES):
            raise TenantBoundaryError("Principal empresarial inválido")

    @property
    def client_id(self) -> UUID:
        return self.client.id


@dataclass(frozen=True, slots=True)
class PlatformPrincipal:
    account_id: UUID
    auth_version: int
    email: str
    full_name: str

    def __post_init__(self) -> None:
        if (not isinstance(self.account_id, UUID) or not self.account_id.int
                or type(self.auth_version) is not int or self.auth_version < 1):
            raise TenantBoundaryError("Principal de plataforma inválido")


@dataclass(frozen=True, slots=True)
class InvitationPrincipal:
    """Capacidad opaca, sin identidad de usuario ni privilegios de plataforma."""

    invitation_id: UUID
    client: ClientContext
    email: str
    role_id: UUID

    def __post_init__(self) -> None:
        if (not isinstance(self.invitation_id, UUID) or not self.invitation_id.int
                or not isinstance(self.role_id, UUID) or not self.role_id.int
                or not isinstance(self.client, ClientContext) or not self.email):
            raise TenantBoundaryError("Capacidad de invitación inválida")

    @property
    def client_id(self) -> UUID:
        return self.client.id


@dataclass(frozen=True, slots=True)
class ClientTaskPrincipal:
    """Tarea interna o herramienta con empresa explícita; sin usuario, rol ni HTTP."""

    client: ClientContext
    purpose: str

    def __post_init__(self) -> None:
        if not isinstance(self.client, ClientContext) or not self.purpose:
            raise TenantBoundaryError("Tarea empresarial requiere empresa y propósito explícitos")

    @property
    def client_id(self) -> UUID:
        return self.client.id


def prepare_candidate_mappers() -> None:
    """Añade columnas al mapper solo en el proceso candidato, antes de usarlo.

    Operación de inicialización idempotente, no un cambio de modo en caliente.
    Conserva clases, relaciones y reglas originales; el DDL lo aplica Alembic.
    """
    global _models
    if _models:
        return
    if "app.main" in sys.modules:
        raise TenantBoundaryError("El mapper candidato requiere un proceso separado de app.main")
    models = {cast(Table, mapper.local_table).name: mapper.class_ for mapper in Base.registry.mappers}
    for name in TENANT_TABLES:
        model = models[name]
        if "client_id" in inspect(model).local_table.c:
            raise TenantBoundaryError("Mapper empresarial ya alterado fuera del inicializador")
    for name in TENANT_TABLES:
        mapper = inspect(models[name])
        table = cast(Table, mapper.local_table)
        table.append_column(Column("client_id", PGUUID(as_uuid=True), nullable=False))
        mapper.add_property("client_id", table.c.client_id)
    user_mapper = inspect(User)
    user_table = cast(Table, user_mapper.local_table)
    for column in new08_user_columns():
        user_table.append_column(column)
        user_mapper.add_property(column.name, column)
    invitation_mapper = inspect(Invitation)
    invitation_table = cast(Table, Invitation.__table__)
    invitation_table.append_column(Column("created_by_platform_id", PGUUID(as_uuid=True)))
    invitation_mapper.add_property("created_by_platform_id", invitation_table.c.created_by_platform_id)
    _models = tuple(models[name] for name in TENANT_TABLES)


def ensure_legacy_mappers() -> None:
    if _models:
        raise TenantBoundaryError("app.main no se mezcla con mappers candidatos en el mismo proceso")


class _GuardedSession(Session):
    def get(self, entity, ident, **kwargs):
        """Lookup ORM explícito: aplica la misma guardia incluso con identity map.

        El get por PK interno de SQLAlchemy construye predicados Core; aquí se
        expresa con el atributo mapeado para no abrir esa excepción a otro SQL.
        """
        if kwargs.get("identity_token") is not None or kwargs.get("bind_arguments"):
            raise TenantBoundaryError("No se cambia identidad/conexión de una sesión limitada")
        mapper = inspect(entity)
        if len(mapper.primary_key) != 1:
            raise TenantBoundaryError("Lookup limitado requiere PK simple")
        key = mapper.primary_key[0].key
        value = ident.get(key) if isinstance(ident, dict) else ident
        if isinstance(value, (tuple, list)):
            if len(value) != 1:
                raise TenantBoundaryError("PK incoherente")
            value = value[0]
        statement = select(entity).where(getattr(entity, key) == value).options(*(kwargs.get("options") or ()))
        if kwargs.get("populate_existing"):
            statement = statement.execution_options(populate_existing=True)
        lock = kwargs.get("with_for_update")
        if lock:
            statement = statement.with_for_update(**(lock if isinstance(lock, dict) else {}))
        return self.execute(statement, execution_options=kwargs.get("execution_options") or {}).scalar_one_or_none()

    def connection(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise TenantBoundaryError("No se expone conexión sin guardia desde la sesión limitada")

    def bulk_save_objects(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise TenantBoundaryError("Usar escrituras ORM limitadas")

    def bulk_insert_mappings(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise TenantBoundaryError("Usar escrituras ORM limitadas")

    def bulk_update_mappings(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise TenantBoundaryError("Usar update ORM limitado")


class BusinessSession(_GuardedSession):
    def __init__(self, *args: Any, principal: BusinessPrincipal, **kwargs: Any):
        if not _models or not isinstance(principal, BusinessPrincipal):
            raise TenantBoundaryError("Sesión requiere mapper y principal empresariales explícitos")
        self.__principal = principal
        super().__init__(*args, **kwargs)

    @property
    def principal(self) -> BusinessPrincipal:
        return self.__principal


class PlatformSession(_GuardedSession):
    def __init__(self, *args: Any, principal: PlatformPrincipal, **kwargs: Any):
        if not isinstance(principal, PlatformPrincipal):
            raise TenantBoundaryError("Sesión requiere principal de plataforma explícito")
        self.__principal = principal
        super().__init__(*args, **kwargs)

    @property
    def principal(self) -> PlatformPrincipal:
        return self.__principal


class InvitationSession(_GuardedSession):
    def __init__(self, *args: Any, principal: InvitationPrincipal, **kwargs: Any):
        if not _models or not isinstance(principal, InvitationPrincipal):
            raise TenantBoundaryError("Sesión requiere capacidad de invitación explícita")
        self.__principal = principal
        super().__init__(*args, **kwargs)

    @property
    def principal(self) -> InvitationPrincipal:
        return self.__principal


class ClientTaskSession(_GuardedSession):
    """Misma frontera ORM que BusinessSession para efectos en segundo plano y herramientas."""

    def __init__(self, *args: Any, principal: ClientTaskPrincipal, **kwargs: Any):
        if not _models or not isinstance(principal, ClientTaskPrincipal):
            raise TenantBoundaryError("Sesión requiere mapper y tarea empresarial explícitos")
        self.__principal = principal
        super().__init__(*args, **kwargs)

    @property
    def principal(self) -> ClientTaskPrincipal:
        return self.__principal


_CLIENT_SESSIONS = (BusinessSession, InvitationSession, ClientTaskSession)


def client_task_session_maker() -> async_sessionmaker[AsyncSession]:
    from app.database import get_engine

    return async_sessionmaker(get_engine(), sync_session_class=ClientTaskSession,
                              expire_on_commit=False, autoflush=False)


def business_session_maker() -> async_sessionmaker[AsyncSession]:
    from app.database import get_engine

    return async_sessionmaker(get_engine(), sync_session_class=BusinessSession,
                              expire_on_commit=False, autoflush=False)


def platform_session_maker() -> async_sessionmaker[AsyncSession]:
    from app.database import get_engine

    return async_sessionmaker(get_engine(), sync_session_class=PlatformSession,
                              expire_on_commit=False, autoflush=False)


def _check_object(session: _GuardedSession, obj: Any) -> None:
    state = inspect(obj)
    table = state.mapper.local_table.name
    if isinstance(session, PlatformSession):
        if table not in {"clients", "platform_accounts"}:
            raise TenantBoundaryError("Plataforma no accede a contenido empresarial")
        return
    if isinstance(session, InvitationSession):
        principal = session.principal
        if obj in session.deleted:
            raise TenantBoundaryError("La capacidad no elimina filas")
        if table == "invitations":
            if state.identity is None or obj.id != principal.invitation_id:
                raise TenantBoundaryError("Solo se consume la invitación de la capacidad")
            if any(attr.history.has_changes() for attr in state.attrs if attr.key != "used_at"):
                raise TenantBoundaryError("La capacidad no modifica la invitación")
            if state.attrs.used_at.history.has_changes() and (
                obj.used_at is None or any(value is not None for value in state.attrs.used_at.history.deleted)
            ):
                raise TenantBoundaryError("La invitación solo puede consumirse una vez")
        elif table == "users":
            if (state.identity is not None or obj.email != principal.email or obj.role_id != principal.role_id
                    or obj.is_active is not True):
                raise TenantBoundaryError("La capacidad solo crea su cuenta invitada")
        else:
            raise TenantBoundaryError("Tabla fuera de la capacidad de invitación")
    if not isinstance(session, _CLIENT_SESSIONS) or table not in TENANT_TABLES:
        raise TenantBoundaryError("La sesión empresarial no modifica catálogos/plataforma")
    if state.identity is not None and state.attrs.id.history.has_changes():
        raise TenantBoundaryError("El UUID persistente no se modifica")
    client_id = state.dict.get("client_id")
    if client_id is None and state.identity is None:
        obj.client_id = session.principal.client_id
    elif client_id != session.principal.client_id or state.attrs.client_id.history.has_changes():
        # En un objeto nuevo, asignar el valor correcto explícitamente es válido.
        if state.identity is not None or client_id != session.principal.client_id:
            raise TenantBoundaryError("Pertenencia empresarial incoherente o modificada")


@event.listens_for(_GuardedSession, "before_attach")
def _before_attach(session: _GuardedSession, obj: Any) -> None:
    _check_object(session, obj)


@event.listens_for(_GuardedSession, "before_flush")
def _before_flush(session: _GuardedSession, flush_context: Any, instances: Any) -> None:
    for obj in session.new | session.dirty | session.deleted:
        # Asignar User.role también marca Role.users como dirty por el backref;
        # no es una escritura del catálogo si ninguna columna/referencia cambió.
        if obj in session.dirty and not session.is_modified(obj, include_collections=False):
            continue
        _check_object(session, obj)


def _local_nodes(elements):
    """Una subconsulta tiene su propio FROM/contexto; no tomar el del contenedor."""
    stack = list(elements)
    while stack:
        node = stack.pop()
        if isinstance(node, (Select, ScalarSelect, CTE, Subquery)):
            continue
        yield node
        stack.extend(node.get_children())


def _validate_select_sources(statement: Select) -> None:
    declared: set[Any] = set()
    for node in _local_nodes((*statement._raw_columns, *statement._from_obj)):
        if node._annotations.get("parentmapper"):
            if isinstance(node, ColumnClause) and isinstance(node.table, (Table, Alias)):
                declared.add(node.table._deannotate())
            elif isinstance(node, (Table, Alias)):
                declared.add(node._deannotate())
    for target, _onclause, _left, _flags in statement._setup_joins:
        if isinstance(target, InstrumentedAttribute) and isinstance(target.property, RelationshipProperty):
            declared.add(target.property.mapper.local_table)
        elif isinstance(target, (Table, Alias)) and target._annotations.get("parentmapper"):
            declared.add(target._deannotate())
    for node in _local_nodes(statement.get_children()):
        if isinstance(node, ColumnClause) and isinstance(node.table, (Table, Alias)):
            if node.table._deannotate() not in declared:
                raise TenantBoundaryError("La subconsulta requiere fuente ORM empresarial explícita")
    # EXISTS().where(Entidad.campo...) puede heredar el plugin ORM sin que
    # with_loader_criteria limite su FROM. Exigir proyección/FROM/joins mapeados.
    if not declared:
        derived = any(isinstance(node, ColumnClause) and isinstance(node.table, (CTE, Subquery))
                      for node in _local_nodes(statement._raw_columns))
        if not derived:
            raise TenantBoundaryError("Subconsulta sin fuente ORM limitada")


@event.listens_for(_GuardedSession, "do_orm_execute")
def _scope_statement(state: ORMExecuteState) -> None:
    session = state.session
    if not state.is_orm_statement or state.is_insert:
        raise TenantBoundaryError("SQL Core/textual e inserts bulk requieren adaptación explícita")
    if state.is_executemany:
        raise TenantBoundaryError("Bulk por listas de parámetros requiere adaptación explícita")
    if state.parameters and any(str(key).startswith(_CONTEXT_BIND) for key in state.parameters):
        raise TenantBoundaryError("El parámetro de contexto es privado de la sesión")
    if isinstance(session, InvitationSession):
        if not state.is_select:
            raise TenantBoundaryError("La capacidad no usa escrituras bulk")
        allowed = {"invitations", "users", "roles"}
    else:
        allowed = (set(TENANT_TABLES) | {"roles"} if isinstance(session, (BusinessSession, ClientTaskSession))
                   else {"clients", "platform_accounts"})
    generated_load = state.is_relationship_load or state.is_column_load
    nodes = tuple(visitors.iterate(cast(ClauseElement, state.statement)))
    mapped_aliases = {node.table for node in nodes if isinstance(node, ColumnClause)
                      and node._annotations.get("parentmapper") and isinstance(node.table, Alias)}
    for node in nodes:
        if isinstance(node, BindParameter) and str(node.key).startswith(_CONTEXT_BIND) and not generated_load:
            raise TenantBoundaryError("No se declara un parámetro de contexto desde la consulta")
        if isinstance(node, TextClause):
            raise TenantBoundaryError("SQL textual no admitido en sesión limitada")
        if isinstance(node, ColumnClause):
            if node.is_literal and node.name != "*":
                raise TenantBoundaryError("Expresión SQL literal no admitida")
            if (isinstance(node.table, (Table, Alias)) and not generated_load
                    and not node._annotations.get("parentmapper")):
                raise TenantBoundaryError("Columna Core mezclada con ORM")
            source = node.table.element if isinstance(node.table, Alias) else node.table
            if isinstance(source, Table) and source.name not in allowed:
                raise TenantBoundaryError("Columna de un contexto no autorizado")
        if isinstance(node, Table) and node.name not in allowed:
            raise TenantBoundaryError("Tabla sin contexto autorizado")
        if not generated_load:
            if (isinstance(node, Alias) and isinstance(node.element, Table)
                    and not node._annotations.get("parentmapper") and node not in mapped_aliases):
                raise TenantBoundaryError("Alias Core sin mapper")
            if isinstance(node, Select):
                if node._propagate_attrs.get("compile_state_plugin") != "orm":
                    raise TenantBoundaryError("Subconsulta Core requiere adaptación explícita")
                _validate_select_sources(node)
                for from_item in (*node._raw_columns, *node._from_obj):
                    if isinstance(from_item, Table) and not from_item._annotations.get("parentmapper"):
                        raise TenantBoundaryError("Tabla Core mezclada con ORM")
    if isinstance(session, _CLIENT_SESSIONS):
        if state.is_update or state.is_delete:
            statement: Any = state.statement
            if statement.table.name not in TENANT_TABLES:
                raise TenantBoundaryError("Catálogo empresarial de solo lectura")
            for node in _local_nodes(statement.get_children()):
                if (isinstance(node, ColumnClause) and isinstance(node.table, (Table, Alias))
                        and node.table._deannotate() is not statement.table._deannotate()):
                    raise TenantBoundaryError("Bulk con otra tabla requiere subconsulta ORM limitada")
            keys = {getattr(key, "key", key) for key in (getattr(state.statement, "_values", None) or {})}
            rows = state.parameters if isinstance(state.parameters, list) else [state.parameters or {}]
            if keys & {"client_id", "id"} or any(set(row) & {"client_id", "id"} for row in rows):
                raise TenantBoundaryError("No se puede modificar pertenencia/UUID con bulk")
        state.statement = state.statement.options(*[
            with_loader_criteria(model, model.client_id == bindparam(_CONTEXT_BIND, session.principal.client_id,
                                                                    type_=PGUUID(as_uuid=True)),
                                 include_aliases=True)
            for model in _models
        ])
        if isinstance(session, InvitationSession):
            state.statement = state.statement.options(
                with_loader_criteria(Invitation, Invitation.id == bindparam(
                    f"{_CONTEXT_BIND}_invitation", session.principal.invitation_id,
                    type_=PGUUID(as_uuid=True)), include_aliases=True),
                with_loader_criteria(User, User.email == bindparam(
                    f"{_CONTEXT_BIND}_email", session.principal.email), include_aliases=True),
            )


def tenant_client(db: AsyncSession) -> ClientContext | None:
    """Empresa inmutable de la sesión limitada; None solo en la sesión legacy."""
    session = getattr(db, "sync_session", None)
    return session.principal.client if isinstance(session, _CLIENT_SESSIONS) else None
