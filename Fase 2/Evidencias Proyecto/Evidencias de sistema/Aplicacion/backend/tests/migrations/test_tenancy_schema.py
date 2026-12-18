"""TRV-01.2: DDL/backfill real en PostgreSQL efímero marcado, sin API/Firebase.

Activar con TRV01_SCHEMA_TESTS=1 y TRV01_RUN_ID del marcador trv01_guard.owner.
La suite habitual las omite: el esquema candidato aún no corresponde al mapper live.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.models import Base
from app.services.auth_service import AuthService
from app.tenancy_schema import (
    CANDIDATE_REVISION,
    LEGACY_REVISION,
    TENANT_TABLES,
    Client,
    PlatformAccount,
    build_tenancy_metadata,
)
from scripts.check_tenancy_migration import configuration, snapshot, verification_engine

pytestmark = pytest.mark.skipif(os.environ.get("TRV01_SCHEMA_TESTS") != "1",
                                reason="requiere PostgreSQL efímero marcado TRV-01")


@pytest.fixture
def database():
    engine = verification_engine()  # Guardia antes de cualquier operación destructiva.
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP SCHEMA public CASCADE")
        connection.exec_driver_sql("CREATE SCHEMA public")
    command.upgrade(configuration(candidate=False), "head")
    yield engine
    engine.dispose()


def initial_client():
    return {"id": str(uuid4()), "code": "company-a", "name": "Company A synthetic fixture"}


def migrate(initial=None):
    command.upgrade(configuration(candidate=True, initial=initial), "head")


def graph(engine, client_id=None, *, suffix="a"):
    """Un recurso en cada tabla; valores distintos y relaciones opcionales reales."""
    metadata = build_tenancy_metadata() if client_id is not None else Base.metadata
    identifiers = {name: uuid4() for name in TENANT_TABLES}
    with engine.begin() as connection:
        role_id = connection.scalar(sa.text("SELECT id FROM roles WHERE name='DEVELOPER'"))
        now = datetime.now(timezone.utc)
        values = {
            "users": {"email": f"dev-{suffix}@trv01-tests.invalid", "full_name": f"Developer {suffix}",
                      "hashed_password": AuthService.hash_password("SyntheticPassword123!"),
                      "role_id": role_id, "preferences": {"theme": "dark", "push": {"enabled": False}}},
            "applications": {"name": f"Application {suffix}", "owner_id": identifiers["users"]},
            "teams": {"name": f"Team {suffix}", "description": "Preserve me"},
            "team_members": {"team_id": identifiers["teams"], "user_id": identifiers["users"], "name": "Member"},
            "epics": {"title": "Epic", "application_id": identifiers["applications"], "team_id": identifiers["teams"]},
            "tickets": {"title": "Ticket", "epic_id": identifiers["epics"], "assignee_id": identifiers["users"],
                        "created_by_id": identifiers["users"], "linked_ticket_id": identifiers["tickets"]},
            "subtasks": {"title": "Subtask", "ticket_id": identifiers["tickets"]},
            "ticket_events": {"ticket_id": identifiers["tickets"], "user_id": identifiers["users"],
                              "from_user_id": identifiers["users"], "to_user_id": identifiers["users"],
                              "event_type": "CREATED", "detail": {"fixture": suffix, "count": 7}},
            "documents": {"filename": "preserve.txt", "file_path": f"documents/{uuid4()}", "file_size": 37,
                          "mime_type": "text/plain", "epic_id": identifiers["epics"],
                          "ticket_id": identifiers["tickets"], "uploaded_by_id": identifiers["users"]},
            "notifications": {"user_id": identifiers["users"], "ticket_id": identifiers["tickets"],
                              "title": "Notification", "message": "Preserve message", "type": "SYSTEM"},
            "incidents": {"title": "Incident", "application_id": identifiers["applications"],
                          "created_by_id": identifiers["users"], "assigned_to_id": identifiers["users"]},
            "meetings": {"title": "Meeting", "scheduled_at": now, "application_id": identifiers["applications"],
                         "created_by_id": identifiers["users"]},
            "meeting_attendances": {"meeting_id": identifiers["meetings"], "user_id": identifiers["users"]},
            "invitations": {"email": f"invite-{suffix}@trv01-tests.invalid", "token_hash": uuid4().hex * 2,
                            "role": "ADMIN", "expires_at": now + timedelta(days=7), "created_by_id": identifiers["users"]},
            "password_reset_tokens": {"user_id": identifiers["users"], "token_hash": uuid4().hex * 2,
                                      "expires_at": now + timedelta(hours=1)},
            "user_devices": {"user_id": identifiers["users"], "token": f"synthetic-fcm-{suffix}",
                             "platform": "ANDROID", "last_seen_at": now},
        }
        for name, row in values.items():
            if client_id is not None:
                row["client_id"] = client_id
            connection.execute(metadata.tables[name].insert().values(id=identifiers[name], **row))
    return identifiers


def test_candidate_is_opt_in_and_empty_database_needs_no_default_company(database):
    assert ScriptDirectory.from_config(configuration(candidate=False)).get_current_head() == LEGACY_REVISION
    assert ScriptDirectory.from_config(configuration(candidate=True)).get_current_head() == CANDIDATE_REVISION
    original = set(Base.metadata.tables)
    migrate()
    metadata = build_tenancy_metadata()
    assert set(Base.metadata.tables) == original
    assert all("client_id" not in table.c for table in Base.metadata.tables.values())
    assert set(metadata.tables) == original | {"clients", "platform_accounts"}
    with database.connect() as connection:
        assert connection.scalar(sa.text("SELECT count(*) FROM clients")) == 0
        assert connection.scalar(sa.text("SELECT count(*) FROM platform_accounts")) == 0
    command.downgrade(configuration(candidate=True), LEGACY_REVISION)


def test_populated_database_requires_explicit_client_before_ddl(database):
    graph(database)
    before = snapshot(database)
    with pytest.raises(ValueError, match="empresa inicial explícita"):
        migrate()
    assert snapshot(database) == before
    assert "clients" not in sa.inspect(database).get_table_names()
    with database.connect() as connection:
        assert connection.scalar(sa.text("SELECT version_num FROM alembic_version")) == LEGACY_REVISION


@pytest.mark.parametrize("invalid", [
    {"id": "not-a-uuid", "code": "valid", "name": "Valid"},
    {"id": "00000000-0000-0000-0000-000000000000", "code": "valid", "name": "Valid"},
    {"id": str(uuid4()), "code": "Invalid Code", "name": "Valid"},
    {"id": str(uuid4()), "code": "valid", "name": "   "},
    {"id": str(uuid4()), "code": "valid"},
])
def test_invalid_initial_client_does_not_change_legacy_schema(database, invalid):
    with pytest.raises(ValueError):
        migrate(invalid)
    assert "clients" not in sa.inspect(database).get_table_names()


def test_backfill_preserves_every_existing_column_and_matches_target_metadata(database):
    graph(database)
    before = snapshot(database)
    initial = initial_client()
    migrate(initial)
    assert snapshot(database) == before
    assert AuthService.verify_password("SyntheticPassword123!", before["users"][0]["hashed_password"])
    inspector = sa.inspect(database)
    compound_count = 0
    for name in TENANT_TABLES:
        column = next(column for column in inspector.get_columns(name) if column["name"] == "client_id")
        assert not column["nullable"] and column["default"] is None
        assert any(index["column_names"] == ["client_id"] for index in inspector.get_indexes(name))
        foreign_keys = inspector.get_foreign_keys(name)
        compound_count += sum(len(key["constrained_columns"]) == 2 for key in foreign_keys)
        with database.connect() as connection:
            assert str(connection.scalar(sa.text(f"SELECT client_id FROM {name}"))) == initial["id"]
    assert compound_count == 29

    def include_object(obj, name, kind, reflected, compare_to):
        if kind == "table":
            return True
        table = getattr(obj, "table", None)
        if table is not None and table.name in {"clients", "platform_accounts"}:
            return True
        if kind == "column":
            return name in {"client_id", "created_by_platform_id"}
        return "client" in (name or "") or name == "uq_devices_active_token" or name == "fk_invitations_platform_creator"

    with database.connect() as connection:
        migration_context = MigrationContext.configure(connection, opts={"include_object": include_object})
        assert compare_metadata(migration_context, build_tenancy_metadata()) == []


def test_every_cross_tenant_reference_is_rejected_at_commit(database):
    initial = initial_client()
    migrate(initial)
    first = graph(database, initial["id"])
    other = uuid4()
    with database.begin() as connection:
        connection.execute(Client.__table__.insert().values(id=other, code="company-b", name="Company B"))
    second = graph(database, other, suffix="b")
    metadata = build_tenancy_metadata()
    tested = 0
    for name in TENANT_TABLES:
        table = metadata.tables[name]
        for constraint in table.foreign_key_constraints:
            if len(constraint.elements) != 2:
                continue
            field = constraint.elements[1].parent.name
            parent = constraint.elements[1].column.table.name
            with pytest.raises(IntegrityError):
                with database.begin() as connection:
                    connection.execute(table.update().where(table.c.id == first[name]).values({field: second[parent]}))
            tested += 1
    assert tested == 29
    with pytest.raises(IntegrityError):
        with database.begin() as connection:
            connection.execute(metadata.tables["teams"].insert().values(name="Without client"))


def test_set_null_cascade_and_restrict_keep_client_identity(database):
    initial = initial_client()
    migrate(initial)
    ids = graph(database, initial["id"])
    metadata = build_tenancy_metadata()
    with database.begin() as connection:
        connection.execute(metadata.tables["users"].delete().where(metadata.tables["users"].c.id == ids["users"]))
    with database.connect() as connection:
        for name, field in [("applications", "owner_id"), ("tickets", "assignee_id"),
                            ("tickets", "created_by_id"), ("team_members", "user_id"),
                            ("ticket_events", "user_id"), ("documents", "uploaded_by_id"),
                            ("meetings", "created_by_id"), ("incidents", "assigned_to_id"),
                            ("invitations", "created_by_id")]:
            table = metadata.tables[name]
            row = connection.execute(sa.select(table.c.client_id, table.c[field]).where(table.c.id == ids[name])).one()
            assert str(row[0]) == initial["id"] and row[1] is None
        for name in ("notifications", "password_reset_tokens", "user_devices", "meeting_attendances"):
            assert connection.scalar(sa.select(sa.func.count()).select_from(metadata.tables[name])) == 0
    with pytest.raises(IntegrityError):
        with database.begin() as connection:
            connection.execute(Client.__table__.delete())
    with database.begin() as connection:
        connection.execute(metadata.tables["applications"].delete())
    with database.connect() as connection:
        for name in ("epics", "tickets", "subtasks", "ticket_events", "documents", "meetings"):
            assert connection.scalar(sa.select(sa.func.count()).select_from(metadata.tables[name])) == 0
        assert connection.scalar(sa.text("SELECT application_id FROM incidents")) is None
        assert str(connection.scalar(sa.text("SELECT client_id FROM incidents"))) == initial["id"]


def test_company_names_device_binding_and_platform_identity_constraints(database):
    initial = initial_client()
    migrate(initial)
    graph(database, initial["id"])
    other = uuid4()
    with database.begin() as connection:
        connection.execute(Client.__table__.insert().values(id=other, code="company-b", name="Company B"))
    ids_b = graph(database, other, suffix="b")
    tables = build_tenancy_metadata().tables
    with database.begin() as connection:
        connection.execute(tables["teams"].insert().values(client_id=other, name="Team a"))
    with pytest.raises(IntegrityError):
        with database.begin() as connection:
            connection.execute(tables["teams"].insert().values(client_id=initial["id"], name="Team a"))
    with pytest.raises(IntegrityError):
        with database.begin() as connection:
            connection.execute(tables["user_devices"].update().where(tables["user_devices"].c.id == ids_b["user_devices"])
                               .values(token="synthetic-fcm-a"))
    with database.begin() as connection:
        connection.execute(tables["user_devices"].update().where(tables["user_devices"].c.client_id == initial["id"])
                           .values(is_active=False))
        connection.execute(tables["user_devices"].update().where(tables["user_devices"].c.id == ids_b["user_devices"])
                           .values(token="synthetic-fcm-a"))
    with pytest.raises(IntegrityError):
        with database.begin() as connection:
            connection.execute(tables["users"].update().where(tables["users"].c.id == ids_b["users"])
                               .values(email="dev-a@trv01-tests.invalid"))
    with database.begin() as connection:
        operator = uuid4()
        connection.execute(PlatformAccount.__table__.insert().values(
            id=operator, email="operator@trv01-tests.invalid", full_name="Platform operator", hashed_password="synthetic-hash"))
        connection.execute(tables["invitations"].update().values(created_by_platform_id=operator))
    with database.begin() as connection:
        connection.execute(PlatformAccount.__table__.delete())
    with database.connect() as connection:
        assert connection.scalar(sa.text("SELECT count(*) FROM invitations WHERE created_by_platform_id IS NOT NULL")) == 0
    with pytest.raises(ValueError, match="downgrade bloqueado"):
        command.downgrade(configuration(candidate=True), LEGACY_REVISION)
    assert "clients" in sa.inspect(database).get_table_names()


def test_platform_account_alone_blocks_downgrade(database):
    migrate()
    with database.begin() as connection:
        connection.execute(PlatformAccount.__table__.insert().values(
            email="operator@trv01-tests.invalid", full_name="Operator", hashed_password="synthetic-hash"))
    with pytest.raises(ValueError, match="downgrade bloqueado"):
        command.downgrade(configuration(candidate=True), LEGACY_REVISION)


def test_single_company_roundtrip_preserves_legacy_fixture_for_restore_rehearsal(database):
    # Dejar un fixture legacy completo al terminar permite ensayar pg_dump/restore
    # externo y ejecutar scripts.check_tenancy_migration sobre esa restauración.
    graph(database)
    before = snapshot(database)
    initial = initial_client()
    migrate(initial)
    migrate(initial)  # Reintento de revisión aplicada: no crea otra empresa.
    with database.connect() as connection:
        assert connection.scalar(sa.text("SELECT count(*) FROM clients")) == 1
    command.downgrade(configuration(candidate=True), LEGACY_REVISION)
    assert snapshot(database) == before
    assert "clients" not in sa.inspect(database).get_table_names()
