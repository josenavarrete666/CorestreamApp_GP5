"""TRV-01.2: candidato de esquema empresarial y backfill explícito.

Revision ID: l8m9n0o1p2q3
Revises: k7l8m9n0o1p2

Solo con alembic-trv01.ini. No importar constantes de la app: esta revisión
congela su propio inventario para poder reproducirse tras cambios posteriores.
"""

import re
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import context, op

revision = "l8m9n0o1p2q3"
down_revision = "k7l8m9n0o1p2"
branch_labels = None
depends_on = None

TABLES = (
    "applications", "documents", "epics", "incidents", "invitations",
    "meeting_attendances", "meetings", "notifications", "password_reset_tokens",
    "subtasks", "team_members", "teams", "ticket_events", "tickets", "user_devices", "users",
)
LINKS = {
    "applications": {"owner_id": "users"},
    "documents": {"epic_id": "epics", "ticket_id": "tickets", "uploaded_by_id": "users"},
    "epics": {"application_id": "applications", "team_id": "teams"},
    "incidents": {"application_id": "applications", "assigned_to_id": "users", "created_by_id": "users"},
    "invitations": {"created_by_id": "users"},
    "meeting_attendances": {"meeting_id": "meetings", "user_id": "users"},
    "meetings": {"application_id": "applications", "created_by_id": "users"},
    "notifications": {"ticket_id": "tickets", "user_id": "users"},
    "password_reset_tokens": {"user_id": "users"},
    "subtasks": {"ticket_id": "tickets"},
    "team_members": {"team_id": "teams", "user_id": "users"},
    "ticket_events": {"from_user_id": "users", "ticket_id": "tickets", "to_user_id": "users", "user_id": "users"},
    "tickets": {"assignee_id": "users", "created_by_id": "users", "epic_id": "epics", "linked_ticket_id": "tickets"},
    "user_devices": {"user_id": "users"},
}


def _require_opt_in() -> None:
    if context.config.get_main_option("tenancy_candidate") != "true" or context.is_offline_mode():
        raise RuntimeError("TRV-01 requiere configuración candidata y conexión online explícita")


def _initial_client() -> dict | None:
    values = context.config.attributes.get("initial_client")
    if values is None:
        arguments = context.get_x_argument(as_dictionary=True)
        values = {name: arguments.get(f"initial_client_{name}") for name in ("id", "code", "name")}
    if not any(values.values()):
        return None
    if set(values) != {"id", "code", "name"} or not all(isinstance(v, str) for v in values.values()):
        raise ValueError("Empresa inicial: especificar id, code y name explícitos")
    try:
        identifier = UUID(values["id"])
    except (ValueError, TypeError) as exc:
        raise ValueError("Empresa inicial: UUID inválido") from exc
    if identifier.int == 0:
        raise ValueError("Empresa inicial: UUID nulo no permitido")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,62}", values["code"]):
        raise ValueError("Empresa inicial: código inválido")
    name = values["name"].strip()
    if not 1 <= len(name) <= 255:
        raise ValueError("Empresa inicial: nombre inválido")
    return {"id": identifier, "code": values["code"], "name": name}


def _entity_columns() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def _drop_global_unique(table: str, column: str) -> None:
    inspector = sa.inspect(op.get_bind())
    for constraint in inspector.get_unique_constraints(table):
        if constraint["column_names"] == [column]:
            op.drop_constraint(constraint["name"], table, type_="unique")
    for index in inspector.get_indexes(table):
        if index["unique"] and index["column_names"] == [column] and not index.get("duplicates_constraint"):
            op.drop_index(index["name"], table_name=table)


def upgrade() -> None:
    _require_opt_in()
    initial = _initial_client()
    # Bloquear escritores antes de decidir si hace falta backfill; toda la
    # revisión y su versión quedan en una única transacción PostgreSQL.
    op.execute("LOCK TABLE " + ", ".join(TABLES) + " IN ACCESS EXCLUSIVE MODE")
    populated = any(op.get_bind().scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {name})")) for name in TABLES)
    if populated and initial is None:
        raise ValueError("TRV-01: existen datos; se requiere empresa inicial explícita antes de DDL")

    clients = op.create_table(
        "clients", *_entity_columns(),
        sa.Column("code", sa.String(63), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("auth_version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("code ~ '^[a-z0-9][a-z0-9-]{2,62}$'", name="ck_clients_code"),
        sa.CheckConstraint("length(trim(name)) > 0", name="ck_clients_name"),
        sa.CheckConstraint("status IN ('ACTIVE', 'SUSPENDED')", name="ck_clients_status"),
        sa.CheckConstraint("auth_version >= 1", name="ck_clients_auth_version"),
    )
    op.create_index("ix_clients_code", "clients", ["code"], unique=True)
    op.create_index("ix_clients_created_at", "clients", ["created_at"])
    op.create_table(
        "platform_accounts", *_entity_columns(),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("auth_version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("email = lower(trim(email)) AND length(email) > 0", name="ck_platform_accounts_email"),
        sa.CheckConstraint("auth_version >= 1", name="ck_platform_accounts_auth_version"),
    )
    op.create_index("ix_platform_accounts_email", "platform_accounts", ["email"], unique=True)
    op.create_index("ix_platform_accounts_created_at", "platform_accounts", ["created_at"])
    if initial is not None:
        op.get_bind().execute(clients.insert().values(**initial))
    for name in TABLES:
        op.add_column(name, sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=True))
        if initial is not None:
            op.get_bind().execute(sa.text(f"UPDATE {name} SET client_id = :client_id"), {"client_id": initial["id"]})
        op.alter_column(name, "client_id", nullable=False)
        op.create_foreign_key(f"fk_{name}_client_id", name, "clients", ["client_id"], ["id"], ondelete="RESTRICT")
        op.create_unique_constraint(f"uq_{name}_client_id_id", name, ["client_id", "id"])
        op.create_index(f"ix_{name}_client_id", name, ["client_id"])
    for name, links in LINKS.items():
        for column, target in links.items():
            op.create_foreign_key(
                f"fk_{name}_{column}_client", name, target,
                ["client_id", column], ["client_id", "id"], deferrable=True, initially="DEFERRED",
            )
    op.add_column("invitations", sa.Column("created_by_platform_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_invitations_platform_creator", "invitations", "platform_accounts",
                          ["created_by_platform_id"], ["id"], ondelete="SET NULL")
    _drop_global_unique("teams", "name")
    op.create_unique_constraint("uq_teams_client_name", "teams", ["client_id", "name"])
    _drop_global_unique("user_devices", "token")
    op.create_unique_constraint("uq_devices_client_token", "user_devices", ["client_id", "token"])
    op.create_index("uq_devices_active_token", "user_devices", ["token"], unique=True,
                    postgresql_where=sa.text("is_active IS TRUE"))


def downgrade() -> None:
    _require_opt_in()
    op.execute("LOCK TABLE clients, platform_accounts, " + ", ".join(TABLES) + " IN ACCESS EXCLUSIVE MODE")
    clients = op.get_bind().scalar(sa.text("SELECT count(*) FROM clients"))
    operators = op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM platform_accounts)"))
    if clients > 1 or operators:
        raise ValueError("TRV-01: downgrade bloqueado con varias empresas o identidades de plataforma")
    # Primero todas las FK compuestas, incluidas referencias a tablas que se
    # procesan antes en orden alfabético; después las claves únicas destino.
    for name, links in LINKS.items():
        for column in links:
            op.drop_constraint(f"fk_{name}_{column}_client", name, type_="foreignkey")
    op.drop_constraint("fk_invitations_platform_creator", "invitations", type_="foreignkey")
    op.drop_column("invitations", "created_by_platform_id")
    op.drop_constraint("uq_teams_client_name", "teams", type_="unique")
    op.create_unique_constraint("teams_name_key", "teams", ["name"])
    op.drop_index("uq_devices_active_token", table_name="user_devices")
    op.drop_constraint("uq_devices_client_token", "user_devices", type_="unique")
    op.create_unique_constraint("uq_user_devices_token", "user_devices", ["token"])
    for name in TABLES:
        op.drop_constraint(f"fk_{name}_client_id", name, type_="foreignkey")
        op.drop_constraint(f"uq_{name}_client_id_id", name, type_="unique")
        op.drop_index(f"ix_{name}_client_id", table_name=name)
        op.drop_column(name, "client_id")
    op.drop_table("platform_accounts")
    op.drop_table("clients")
