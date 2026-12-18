"""Modelo físico candidato TRV-01.2, independiente del mapper empresarial activo.

La API legacy sigue sobre Base.metadata hasta integrar el contexto TRV-01.3/4.
build_tenancy_metadata() permite contrastar el esquema candidato sin cambiar esos
mappers ni asignar un tenant implícito a las escrituras de la API actual.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID as PyUUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.models import Base
from app.models.base import BaseEntity

LEGACY_REVISION = "k7l8m9n0o1p2"
CANDIDATE_REVISION = "new08_auth_0001"
TENANT_TABLES = (
    "applications", "documents", "epics", "incidents", "invitations",
    "meeting_attendances", "meetings", "notifications", "password_reset_tokens",
    "subtasks", "team_members", "teams", "ticket_events", "tickets", "user_devices", "users",
)


class PlatformBase(DeclarativeBase):
    """Metadata administrativa: no añade tablas a Base.metadata por importación."""


class Client(PlatformBase, BaseEntity):
    __tablename__ = "clients"
    __table_args__ = (
        CheckConstraint("code ~ '^[a-z0-9][a-z0-9-]{2,62}$'", name="ck_clients_code"),
        CheckConstraint("length(trim(name)) > 0", name="ck_clients_name"),
        CheckConstraint("status IN ('ACTIVE', 'SUSPENDED')", name="ck_clients_status"),
        CheckConstraint("auth_version >= 1", name="ck_clients_auth_version"),
        CheckConstraint("plan IN ('BASIC', 'PROFESSIONAL')", name="ck_clients_plan"),
        CheckConstraint("(retention_hold_days IS NULL) = (retention_hold_until IS NULL) "
                        "AND (retention_hold_days IS NULL OR retention_hold_days >= 1)",
                        name="ck_clients_retention_hold"),
    )

    code: Mapped[str] = mapped_column(String(63), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="ACTIVE")
    auth_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    plan: Mapped[str] = mapped_column(String(16), nullable=False, server_default="BASIC")
    # TRV-08: plazo anterior que se conserva tras bajar de plan, hasta la fecha indicada.
    retention_hold_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retention_hold_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mfa_required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    google_sso_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class PlatformAccount(PlatformBase, BaseEntity):
    __tablename__ = "platform_accounts"
    __table_args__ = (
        CheckConstraint("email = lower(trim(email)) AND length(email) > 0",
                        name="ck_platform_accounts_email"),
        CheckConstraint("auth_version >= 1", name="ck_platform_accounts_auth_version"),
    )

    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    auth_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class TenantEntity:
    """Mixin reservado a la integración del mapper; no tiene default de empresa."""

    client_id: Mapped[PyUUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clients.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )


def new08_user_columns() -> tuple[Column, ...]:
    return (
        Column("mfa_secret", String(255)),
        Column("mfa_last_counter", Integer),
        Column("mfa_recovery_hash", String(64)),
        Column("google_subject", String(255)),
    )


def build_tenancy_metadata() -> MetaData:
    """Proyección física empresarial sin modificar Table/mapper legacy alguno."""
    metadata = MetaData()
    for table in Base.metadata.tables.values():
        table.to_metadata(metadata)
    for table in PlatformBase.metadata.tables.values():
        table.to_metadata(metadata)
    for name in TENANT_TABLES:
        table = metadata.tables[name]
        if "client_id" not in table.c:
            table.append_column(Column("client_id", UUID(as_uuid=True), nullable=False))
        table.append_constraint(ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=f"fk_{name}_client_id", ondelete="RESTRICT",
        ))
        table.append_constraint(UniqueConstraint("client_id", "id", name=f"uq_{name}_client_id_id"))
        Index(f"ix_{name}_client_id", table.c.client_id)
    for name in TENANT_TABLES:
        table = metadata.tables[name]
        # Mantener las FK simples y sus CASCADE/SET NULL. La FK adicional valida
        # pertenencia al commit, después de que SET NULL haya limpiado solo el ID.
        for constraint in list(table.foreign_key_constraints):
            if len(constraint.elements) != 1:
                continue
            element = constraint.elements[0]
            target = element.column.table.name
            if target not in TENANT_TABLES:
                continue
            column = element.parent.name
            table.append_constraint(ForeignKeyConstraint(
                ["client_id", column], [f"{target}.client_id", f"{target}.id"],
                name=f"fk_{name}_{column}_client", deferrable=True, initially="DEFERRED",
            ))
    invitations = metadata.tables["invitations"]
    users = metadata.tables["users"]
    for security_column in new08_user_columns():
        if security_column.name not in users.c:
            users.append_column(security_column)
    users.append_constraint(UniqueConstraint("google_subject", name="uq_users_google_subject"))
    if "created_by_platform_id" not in invitations.c:
        invitations.append_column(Column("created_by_platform_id", UUID(as_uuid=True), nullable=True))
    invitations.append_constraint(ForeignKeyConstraint(
        ["created_by_platform_id"], ["platform_accounts.id"],
        name="fk_invitations_platform_creator", ondelete="SET NULL",
    ))
    teams = metadata.tables["teams"]
    for index in teams.indexes:
        if [column.name for column in index.columns] == ["name"]:
            index.unique = False
    teams.append_constraint(UniqueConstraint("client_id", "name", name="uq_teams_client_name"))
    devices = metadata.tables["user_devices"]
    for unique in list(devices.constraints):
        if isinstance(unique, UniqueConstraint) and list(unique.columns.keys()) == ["token"]:
            devices.constraints.remove(unique)
    devices.append_constraint(UniqueConstraint("client_id", "token", name="uq_devices_client_token"))
    Index("uq_devices_active_token", devices.c.token, unique=True,
          postgresql_where=devices.c.is_active.is_(True))
    return metadata
