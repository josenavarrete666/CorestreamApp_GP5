"""TRV-08: periodo de gracia de la retención de auditoría al bajar de plan.

Revision ID: n0o1p2q3r4s5
Revises: m9n0o1p2q3r4

Los plazos por plan viven en app/plans.py; aquí solo se guarda el plazo anterior
que se conserva tras una bajada de plan, y hasta cuándo. Sin filas afectadas.
"""

import sqlalchemy as sa

from alembic import context, op

revision = "n0o1p2q3r4s5"
down_revision = "m9n0o1p2q3r4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if context.config.get_main_option("tenancy_candidate") != "true" or context.is_offline_mode():
        raise RuntimeError("TRV-08 requiere configuración candidata y conexión online explícita")
    op.add_column("clients", sa.Column("retention_hold_days", sa.Integer(), nullable=True))
    op.add_column("clients", sa.Column("retention_hold_until", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_clients_retention_hold", "clients",
        "(retention_hold_days IS NULL) = (retention_hold_until IS NULL) "
        "AND (retention_hold_days IS NULL OR retention_hold_days >= 1)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_clients_retention_hold", "clients", type_="check")
    op.drop_column("clients", "retention_hold_until")
    op.drop_column("clients", "retention_hold_days")
