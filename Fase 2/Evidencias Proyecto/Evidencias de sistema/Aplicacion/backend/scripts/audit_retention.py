"""TRV-08: retención de auditoría por plan comercial, contra Elasticsearch real.

Borra, empresa por empresa, los eventos más antiguos que el plazo vigente de su
plan (`app/plans.py`), respetando el periodo de gracia tras bajar de plan. Los
eventos sin empresa (plataforma, sistema, v1) usan el plazo global.

- Solo la identidad `audit_retention` puede borrar, y solo en el índice de auditoría.
- Cada ejecución queda registrada como evento firmado `audit.retention_purge`.
- Es idempotente: un corte a mitad se completa en la siguiente ejecución, y no toca
  el spool ni el checkpoint del collector.
- Un plan desconocido no borra nada: borrar es irreversible.

Uso: `python -m scripts.audit_retention [--dry-run]` (servicio `audit-retention`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import UUID

from app import plans
from app.audit import configure_audit, emit, system_context
from scripts.audit_collector import INDEX, request_json

USER = "audit_retention"


@dataclass(frozen=True)
class ClientPolicy:
    id: UUID
    plan: str | None
    hold_days: int | None
    hold_until: datetime | None


@dataclass(frozen=True)
class Purge:
    client_id: UUID | None  # None: eventos sin empresa
    retention_days: int | None
    cutoff: datetime | None
    deleted: int
    outcome: str  # success | skipped | error


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def client_query(client_id: UUID, cutoff: datetime) -> dict[str, Any]:
    return {"bool": {"filter": [{"term": {"client_id": str(client_id)}},
                                {"range": {"occurred_at": {"lt": iso(cutoff)}}}]}}


def global_query(cutoff: datetime) -> dict[str, Any]:
    return {"bool": {"must_not": [{"exists": {"field": "client_id"}}],
                     "filter": [{"range": {"occurred_at": {"lt": iso(cutoff)}}}]}}


Request = Callable[..., tuple[int, dict]]


class Engine:
    """Acceso mínimo al motor: contar o borrar por consulta, nunca otra operación."""

    def __init__(self, url: str, password: str, request: Request = request_json):
        self.url = url.rstrip("/")
        self.password = password
        self.request = request

    def count(self, query: dict[str, Any]) -> int:
        status, body = self.request(f"{self.url}/{INDEX}/_count", USER, self.password, "POST", {"query": query})
        if status != 200:
            raise RuntimeError(f"audit.retention_count_status_{status}")
        return int(body.get("count", 0))

    def delete(self, query: dict[str, Any]) -> int:
        status, body = self.request(
            f"{self.url}/{INDEX}/_delete_by_query?conflicts=proceed&wait_for_completion=true",
            USER, self.password, "POST", {"query": query}, timeout=300,
        )
        # Sin refresh=true: exigiría el privilegio maintenance, que la retención no necesita.
        if status != 200 or body.get("failures"):
            raise RuntimeError(f"audit.retention_delete_status_{status}")
        return int(body.get("deleted", 0))


def purge(engine: Engine, policies: list[ClientPolicy], now: datetime, *, dry_run: bool = False) -> list[Purge]:
    results: list[Purge] = []
    targets: list[tuple[UUID | None, int | None]] = [
        (policy.id, plans.effective_retention_days(policy.plan, policy.hold_days, policy.hold_until, now))
        for policy in policies
    ]
    targets.append((None, plans.GLOBAL_RETENTION_DAYS))
    for client_id, days in targets:
        if days is None:
            results.append(Purge(client_id, None, None, 0, "skipped"))
            continue
        cutoff = now - timedelta(days=days)
        query = global_query(cutoff) if client_id is None else client_query(client_id, cutoff)
        try:
            deleted = engine.count(query) if dry_run else engine.delete(query)
            results.append(Purge(client_id, days, cutoff, deleted, "success"))
        except Exception:
            # Una empresa con error no impide aplicar la política a las demás.
            results.append(Purge(client_id, days, cutoff, 0, "error"))
    return results


async def load_policies() -> list[ClientPolicy]:
    """Lee planes y gracias; sin tabla `clients` (legacy) solo aplica el plazo global."""
    from sqlalchemy import inspect, select

    from app.database import dispose_engine, get_engine
    from app.tenancy_schema import Client

    table = Client.__table__
    try:
        async with get_engine().connect() as connection:
            present = await connection.run_sync(lambda sync: inspect(sync).has_table("clients"))
            if not present:
                return []
            columns = await connection.run_sync(lambda sync: {c["name"] for c in inspect(sync).get_columns("clients")})
            hold = "retention_hold_days" in columns
            statement = select(table.c.id, table.c.plan, *(
                (table.c.retention_hold_days, table.c.retention_hold_until) if hold else ()))
            rows = (await connection.execute(statement)).all()
    finally:
        await dispose_engine()
    return [ClientPolicy(row[0], row[1], row[2] if hold else None, row[3] if hold else None) for row in rows]


def record(results: list[Purge], *, dry_run: bool) -> None:
    for item in results:
        with system_context("audit.retention_purge"):
            emit("audit.retention_purge", item.outcome, kind="retention", resource_type="audit_events",
                 target_client_id=item.client_id, change_count=item.deleted,
                 retention_days=item.retention_days, operation="dry_run" if dry_run else "delete")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Solo cuenta lo que se borraría")
    args = parser.parse_args()
    from app.config import get_settings

    settings = get_settings()
    configure_audit(settings.AUDIT_SPOOL_DIR, settings.AUDIT_SIGNING_KEY_FILE, settings.AUDIT_REQUIRED,
                    schema_version=2)
    password = Path(os.environ.get("AUDIT_RETENTION_PASSWORD_FILE",
                                   "/run/secrets/audit_retention_password")).read_text().strip()
    engine = Engine(os.environ.get("AUDIT_SEARCH_URL", "http://audit-search:9200"), password)
    now = datetime.now(timezone.utc)
    results = purge(engine, asyncio.run(load_policies()), now, dry_run=args.dry_run)
    record(results, dry_run=args.dry_run)
    print(json.dumps({"event": "audit.retention", "dry_run": args.dry_run, "results": [
        {"client_id": str(item.client_id) if item.client_id else None, "retention_days": item.retention_days,
         "deleted": item.deleted, "outcome": item.outcome} for item in results]}))
    if any(item.outcome == "error" for item in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
