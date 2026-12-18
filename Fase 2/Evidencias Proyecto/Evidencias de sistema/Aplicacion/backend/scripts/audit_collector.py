"""Recolector TRV-07: verifica firmas/cadena, entrega create-only y checkpoint durable.

Ante rechazo, timeout o contenido inválido no se avanza el offset. Un timeout de
Elasticsearch se reintenta con el mismo event_id.

TRV-08: el spool es un búfer de entrega, no el almacén. Se retiran solo archivos de
stream ya entregados por completo y sin escrituras durante el plazo mínimo de los
planes; su fila de offsets queda marcada como archivada y la cadena que sigue en el
motor se verifica igual. Nunca se trunca un archivo ni se reinicia un checkpoint.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.audit import canonical, identifier, verify_event

INDEX = "corestream-audit-v1"
ROTATION_INTERVAL_SECONDS = 3600


def spool_retention_days() -> int:
    """Por omisión el plazo más corto de los planes: el spool nunca retiene más que el motor."""
    from app.plans import RETENTION_DAYS

    value = int(os.environ.get("AUDIT_SPOOL_RETENTION_DAYS") or min(RETENTION_DAYS.values()))
    if value < 1:
        raise ValueError("audit.invalid_spool_retention")
    return value


def request_json(url: str, user: str, password: str, method: str = "GET",
                 body: dict[str, Any] | None = None, timeout: float = 10) -> tuple[int, dict]:
    authorization = base64.b64encode(f"{user}:{password}".encode()).decode()
    request = Request(url, data=canonical(body) if body is not None else None, method=method,
                      headers={"Authorization": f"Basic {authorization}",
                               "Content-Type": "application/json", "kbn-xsrf": "corestream-audit"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, {} if method == "HEAD" else json.load(response)
    except HTTPError as exc:
        # Don't log error bodies, credentials or URLs; callers classify status.
        with exc:
            return exc.code, {}


class Collector:
    def __init__(self, spool: Path, state: Path, public_keys: Path, url: str, password: str):
        self.spool = spool
        self.public_keys = public_keys
        self.url = url.rstrip("/")
        self.password = password
        self.health_file = state.with_name("health.json")
        state.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(state)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS offsets ("
                        "file TEXT PRIMARY KEY, position INTEGER, sequence INTEGER, digest TEXT)")
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(offsets)")}
        if "archived" not in columns:  # Ampliación aditiva TRV-08 de un estado existente.
            self.db.execute("ALTER TABLE offsets ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
        self.db.commit()
        self.last_rotation = 0.0

    def public_key(self, key_id: str) -> Ed25519PublicKey:
        if len(key_id) != 32 or any(c not in "0123456789abcdef" for c in key_id):
            raise ValueError("audit.invalid_key_id")
        key = serialization.load_pem_public_key((self.public_keys / f"{key_id}.pem").read_bytes())
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError("audit.invalid_public_key")
        return key

    def deliver(self, event: dict) -> None:
        event_id = identifier(event.get("event_id"))
        if not event_id:
            raise ValueError("audit.invalid_event_id")
        status, _ = request_json(
            f"{self.url}/{INDEX}/_create/{quote(event_id)}", "audit_ingest", self.password,
            "PUT", event,
        )
        if status not in {201, 409}:
            raise RuntimeError(f"audit.index_status_{status}")

    def collect_once(self, limit: int = 500) -> int:
        processed = 0
        paths = sorted(self.spool.glob("*.jsonl"))
        present = {path.name for path in paths}
        if any(file not in present for (file,) in self.db.execute("SELECT file FROM offsets WHERE archived=0")):
            raise ValueError("audit.spool_missing")
        for path in paths:
            if identifier(path.stem) is None:
                continue
            row = self.db.execute("SELECT position, sequence, digest, archived FROM offsets WHERE file=?",
                                  (path.name,)).fetchone()
            if row and row[3]:
                if path.stat().st_size == row[0]:
                    continue  # Archivado con borrado interrumpido; la rotación lo retira.
                raise ValueError("audit.archived_stream_reappeared")
            row = row[:3] if row else None
            position, sequence, digest = row or (0, 0, "0" * 64)
            if path.stat().st_size < position:
                raise ValueError("audit.spool_truncated")
            with path.open("rb") as source:
                source.seek(position)
                while processed < limit:
                    line = source.readline(1024 * 1024)
                    if not line:
                        break
                    if not line.endswith(b"\n"):
                        if len(line) >= 1024 * 1024:
                            raise ValueError("audit.record_too_large")
                        if time.time() - path.stat().st_mtime > 30:
                            raise ValueError("audit.stale_partial_record")
                        break  # Append en curso: conservar offset y esperar.
                    event = json.loads(line)
                    integrity = event["integrity"]
                    verify_event(event, self.public_key(integrity["key_id"]))
                    if (integrity["stream_id"] != path.stem or integrity["sequence"] != sequence + 1
                            or integrity["previous_hash"] != digest):
                        raise ValueError("audit.chain_discontinuity")
                    self.deliver(event)
                    position, sequence, digest = source.tell(), integrity["sequence"], integrity["payload_sha256"]
                    self.db.execute("INSERT OR REPLACE INTO offsets (file, position, sequence, digest, archived) "
                                    "VALUES (?, ?, ?, ?, 0)", (path.name, position, sequence, digest))
                    self.db.commit()  # Solo después de ACK; crash antes => retry idempotente.
                    processed += 1
            if processed >= limit:
                break
        return processed

    def rotate(self, now: float, retention_days: int) -> list[str]:
        """Retira streams entregados por completo e inactivos más que el plazo indicado."""
        removed: list[str] = []
        limit = now - retention_days * 86400
        rows = self.db.execute("SELECT file, position FROM offsets WHERE archived=0").fetchall()
        for file, position in rows:
            path = self.spool / file
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue  # collect_once informa la ausencia; aquí no se marca nada.
            if stat.st_size != position or stat.st_mtime >= limit:
                continue  # Pendiente de entrega o con escrituras recientes: se conserva.
            # Marcar antes de borrar: un corte deja un archivo archivado presente, que se
            # vuelve a borrar en la próxima rotación, nunca un checkpoint sin archivo.
            self.db.execute("UPDATE offsets SET archived=1 WHERE file=?", (file,))
            self.db.commit()
            path.unlink(missing_ok=True)
            removed.append(file)
        # Completa borrados interrumpidos, solo si el archivo sigue idéntico al entregado.
        for file, position in self.db.execute("SELECT file, position FROM offsets WHERE archived=1").fetchall():
            path = self.spool / file
            if path.exists() and path.stat().st_size == position:
                path.unlink()
        return removed

    def rotate_if_due(self, now: float, retention_days: int) -> list[str]:
        if now - self.last_rotation < ROTATION_INTERVAL_SECONDS:
            return []
        self.last_rotation = now
        return self.rotate(now, retention_days)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    collector = Collector(
        Path(os.environ.get("AUDIT_SPOOL_DIR", "/app/audit")),
        Path(os.environ.get("AUDIT_COLLECTOR_STATE", "/app/audit-state/offsets.sqlite3")),
        Path(os.environ.get("AUDIT_PUBLIC_KEYS", "/run/audit-public")),
        os.environ.get("AUDIT_SEARCH_URL", "http://audit-search:9200"),
        Path(os.environ.get("AUDIT_INGEST_PASSWORD_FILE", "/run/secrets/audit_ingest_password")).read_text().strip(),
    )
    retention_days = spool_retention_days()
    while True:
        try:
            removed = collector.rotate_if_due(time.time(), retention_days)
            if removed:
                print(json.dumps({"event": "audit.spool_rotate", "removed_streams": len(removed),
                                  "retention_days": retention_days,
                                  "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}), flush=True)
            processed = collector.collect_once()
            health = {"status": "ok", "checked_at": time.time()}
            collector.health_file.write_text(json.dumps(health))
            if processed:
                print(json.dumps({"event": "audit.collect", "indexed_or_duplicate": processed}), flush=True)
            if args.once:
                return
            time.sleep(1 if processed else 3)
        except Exception as exc:
            try:
                collector.health_file.write_text(json.dumps({"status": "error", "checked_at": time.time()}))
            except OSError:
                pass
            print(json.dumps({"event": "audit.collect_error", "type": type(exc).__name__,
                              "reason": str(exc) if str(exc).startswith("audit.") else "unavailable"}), flush=True)
            if args.once:
                raise SystemExit(1) from None
            time.sleep(5)


if __name__ == "__main__":
    main()
