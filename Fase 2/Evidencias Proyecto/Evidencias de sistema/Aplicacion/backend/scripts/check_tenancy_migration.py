"""Verifica backfill sobre un fixture PostgreSQL restaurado, nunca sobre desarrollo.

Requiere corestream_test en loopback dentro del contenedor efímero, RUN_ID y
marcador de propiedad. No crea/reinicia bases ni lee credenciales de la instalación.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy.engine import Engine, make_url

from alembic import command
from app.models import Base
from app.tenancy_schema import CANDIDATE_REVISION, TENANT_TABLES

ROOT = Path(__file__).resolve().parents[1]


def verification_engine() -> Engine:
    raw = os.environ.get("TEST_DATABASE_URL", "")
    url = make_url(raw)
    if (os.environ.get("TRV01_SCHEMA_TESTS") != "1" or url.database != "corestream_test"
            or url.host != "127.0.0.1" or make_url(os.environ.get("DATABASE_URL", "")) != url):
        raise ValueError("TRV-01 requiere destino corestream_test loopback y opt-in de ensayo")
    run_id = str(UUID(os.environ.get("TRV01_RUN_ID", "")))
    engine = sa.create_engine(url.set(drivername="postgresql+psycopg2"), echo=False)
    try:
        with engine.connect() as connection:
            marker = connection.scalar(sa.text("SELECT run_id FROM trv01_guard.owner"))
        if marker != run_id:
            raise ValueError("El destino no pertenece a este ensayo TRV-01")
    except Exception:
        engine.dispose()
        raise
    return engine


def configuration(*, candidate: bool, initial: dict | None = None) -> Config:
    config = Config(str(ROOT / ("alembic-trv01.ini" if candidate else "alembic.ini")))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    if initial is not None:
        config.attributes["initial_client"] = initial
    return config


def snapshot(engine: Engine) -> dict[str, list[dict]]:
    """Solo columnas preexistentes: compara valores completos, incluidos hashes."""
    with engine.connect() as connection:
        return {
            table.name: [dict(row) for row in connection.execute(
                sa.select(*table.columns).order_by(table.c.id)
            ).mappings()]
            for table in sorted(Base.metadata.tables.values(), key=lambda table: table.name)
        }


def digest(values: dict) -> str:
    encoded = json.dumps(values, default=str, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def verify_restored_fixture() -> dict:
    engine = verification_engine()
    try:
        before = snapshot(engine)
        if any(not before[table] for table in TENANT_TABLES):
            raise ValueError("El fixture restaurado debe cubrir las 16 tablas empresariales")
        identifier = uuid4()
        config = configuration(candidate=True, initial={
            "id": str(identifier), "code": "restore-rehearsal", "name": "TRV-01 restore rehearsal",
        })
        command.upgrade(config, "head")
        after = snapshot(engine)
        if before != after:
            raise AssertionError("La migración cambió columnas de negocio preexistentes")
        with engine.connect() as connection:
            for table in TENANT_TABLES:
                wrong = connection.scalar(sa.text(
                    f"SELECT count(*) FROM {table} WHERE client_id IS DISTINCT FROM :client"
                ), {"client": identifier})
                if wrong:
                    raise AssertionError(f"Backfill incompleto: {table}")
        return {"revision": CANDIDATE_REVISION, "restoredFixture": True,
                "rowCounts": {table: len(rows) for table, rows in before.items()},
                "beforeDigest": digest(before), "afterDigest": digest(after),
                "existingValuesPreserved": True, "businessRuntimeIsolationVerified": False}
    finally:
        engine.dispose()


if __name__ == "__main__":
    print(json.dumps(verify_restored_fixture(), sort_keys=True))
