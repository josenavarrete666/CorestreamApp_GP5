"""NEW-08 en el esquema multiempresa. Las políticas nacen desactivadas."""

import sqlalchemy as sa

from alembic import context, op

revision = "new08_auth_0001"
down_revision = "n0o1p2q3r4s5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if context.config.get_main_option("tenancy_candidate") != "true":
        raise RuntimeError("NEW-08 requiere el esquema multiempresa")
    op.add_column("clients", sa.Column("mfa_required", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("clients", sa.Column("google_sso_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("mfa_secret", sa.String(255)))
    op.add_column("users", sa.Column("mfa_last_counter", sa.Integer()))
    op.add_column("users", sa.Column("mfa_recovery_hash", sa.String(64)))
    op.add_column("users", sa.Column("google_subject", sa.String(255)))
    op.create_unique_constraint("uq_users_google_subject", "users", ["google_subject"])


def downgrade() -> None:
    connection = op.get_bind()
    in_use = connection.scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM clients WHERE mfa_required OR google_sso_enabled)
            OR EXISTS (SELECT 1 FROM users WHERE mfa_secret IS NOT NULL OR google_subject IS NOT NULL)
    """))
    if in_use:
        raise RuntimeError("NEW-08 tiene políticas o cuentas configuradas; el downgrade perdería esos datos")
    op.drop_constraint("uq_users_google_subject", "users", type_="unique")
    for name in ("google_subject", "mfa_recovery_hash", "mfa_last_counter", "mfa_secret"):
        op.drop_column("users", name)
    op.drop_column("clients", "google_sso_enabled")
    op.drop_column("clients", "mfa_required")
