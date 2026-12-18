"""TRV-02: plan comercial de cada empresa.

Revision ID: m9n0o1p2q3r4
Revises: l8m9n0o1p2q3

Las empresas existentes conservan todas sus funciones (PROFESSIONAL). Una fila
insertada sin plan explícito recibe el plan mínimo.
"""

import sqlalchemy as sa

from alembic import context, op

revision = "m9n0o1p2q3r4"
down_revision = "l8m9n0o1p2q3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if context.config.get_main_option("tenancy_candidate") != "true" or context.is_offline_mode():
        raise RuntimeError("TRV-02 requiere configuración candidata y conexión online explícita")
    op.add_column("clients", sa.Column("plan", sa.String(16), nullable=False, server_default="PROFESSIONAL"))
    op.alter_column("clients", "plan", server_default="BASIC")
    op.create_check_constraint("ck_clients_plan", "clients", "plan IN ('BASIC', 'PROFESSIONAL')")


def downgrade() -> None:
    op.drop_constraint("ck_clients_plan", "clients", type_="check")
    op.drop_column("clients", "plan")
