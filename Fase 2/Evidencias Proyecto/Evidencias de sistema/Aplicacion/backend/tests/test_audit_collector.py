"""ACK/timeout, replay idempotente e integridad con un HTTP sink real de prueba."""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.audit import AuditWriter
from scripts.audit_collector import Collector


@pytest.fixture
def pipeline(tmp_path):
    key = Ed25519PrivateKey.generate()
    private_file = tmp_path / "signing.pem"
    private_file.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                             serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()))
    spool, public = tmp_path / "spool", tmp_path / "public"
    public.mkdir()
    writer = AuditWriter(str(spool), str(private_file), True)
    (public / f"{writer.key_id}.pem").write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    stored = {}
    state = {"available": True, "requests": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_PUT(self):
            state["requests"] += 1
            document = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            status = 503 if not state["available"] else 409 if self.path in stored else 201
            if status == 201:
                stored[self.path] = document
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    database = tmp_path / "state" / "offsets.sqlite3"

    def collector():
        return Collector(spool, database, public, f"http://127.0.0.1:{server.server_port}", "TEST_PASSWORD")

    try:
        yield writer, collector, stored, state, spool
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def _event(writer):
    return writer.write({"event_id": str(uuid4()), "action": "auth.logout", "outcome": "success"})


def test_outage_keeps_offset_then_restart_recovers_without_duplicates(pipeline):
    writer, factory, stored, state, _ = pipeline
    _event(writer)
    state["available"] = False
    first = factory()
    with pytest.raises(RuntimeError, match="503"):
        first.collect_once()
    assert first.db.execute("SELECT count(*) FROM offsets").fetchone()[0] == 0
    first.db.close()
    state["available"] = True
    restarted = factory()
    assert restarted.collect_once() == 1
    assert len(stored) == 1
    assert restarted.collect_once() == 0
    restarted.db.close()


def test_ack_before_checkpoint_replay_uses_create_and_accepts_409(pipeline):
    writer, factory, stored, state, _ = pipeline
    event = _event(writer)
    first = factory()
    first.deliver(event)  # Crash window: sink ACK'd but offset not committed.
    first.db.close()
    restarted = factory()
    assert restarted.collect_once() == 1
    assert len(stored) == 1 and state["requests"] == 2
    assert all("/_create/" in path for path in stored)
    restarted.db.close()


def test_tamper_and_chain_gap_are_rejected_before_indexing(pipeline):
    writer, factory, stored, state, spool = pipeline
    first = _event(writer)
    second = _event(writer)
    source = next(spool.glob("*.jsonl"))
    # Removing a valid signed predecessor must fail chain validation.
    source.write_text(json.dumps(second) + "\n")
    collector = factory()
    with pytest.raises(ValueError, match="chain"):
        collector.collect_once()
    first["action"] = "auth.forged"
    source.write_text(json.dumps(first) + "\n")
    with pytest.raises(ValueError, match="modified"):
        collector.collect_once()
    assert stored == {} and state["requests"] == 0
    collector.db.close()


def test_acknowledged_stream_removal_is_detected(pipeline):
    writer, factory, _, _, spool = pipeline
    _event(writer)
    collector = factory()
    assert collector.collect_once() == 1
    next(spool.glob("*.jsonl")).unlink()
    with pytest.raises(ValueError, match="spool_missing"):
        collector.collect_once()
    collector.db.close()


def test_partial_record_waits_but_abandoned_tail_degrades_collector(pipeline):
    writer, factory, stored, _, spool = pipeline
    _event(writer)
    path = next(spool.glob("*.jsonl"))
    record = path.read_bytes()
    path.write_bytes(record[:-1])
    collector = factory()
    assert collector.collect_once() == 0 and stored == {}
    os.utime(path, (1, 1))
    with pytest.raises(ValueError, match="stale_partial_record"):
        collector.collect_once()
    path.write_bytes(record)
    assert collector.collect_once() == 1
    collector.db.close()


# --- TRV-08: rotación del spool -------------------------------------------------

def _age(path, days):
    old = path.stat().st_mtime - days * 86400
    os.utime(path, (old, old))


def test_rotation_removes_only_delivered_and_idle_streams(pipeline):
    writer, factory, stored, _, spool = pipeline
    _event(writer)
    collector = factory()
    assert collector.collect_once() == 1
    stream = next(spool.glob("*.jsonl"))
    now = stream.stat().st_mtime
    assert collector.rotate(now, 30) == []  # Escrito recién: se conserva.
    _age(stream, 31)
    assert collector.rotate(now, 30) == [stream.name]
    assert not stream.exists()
    # El checkpoint no exige el archivo retirado y el motor conserva el evento.
    assert collector.collect_once() == 0
    assert len(stored) == 1
    collector.db.close()


def test_rotation_keeps_streams_with_pending_delivery(pipeline):
    writer, factory, _, _, spool = pipeline
    _event(writer)
    collector = factory()
    collector.collect_once()
    _event(writer)  # Evento nuevo aún no entregado.
    stream = next(spool.glob("*.jsonl"))
    _age(stream, 31)
    assert collector.rotate(stream.stat().st_mtime + 31 * 86400, 30) == []
    assert stream.exists()
    collector.db.close()


def test_interrupted_deletion_is_completed_and_never_blocks_collection(pipeline):
    writer, factory, _, _, spool = pipeline
    _event(writer)
    collector = factory()
    collector.collect_once()
    stream = next(spool.glob("*.jsonl"))
    # Corte entre marcar y borrar: archivo archivado todavía presente.
    collector.db.execute("UPDATE offsets SET archived=1")
    collector.db.commit()
    assert collector.collect_once() == 0
    collector.rotate(stream.stat().st_mtime, 30)
    assert not stream.exists()
    collector.db.close()


def test_archived_stream_with_new_content_stops_loudly(pipeline):
    writer, factory, _, _, spool = pipeline
    _event(writer)
    collector = factory()
    collector.collect_once()
    stream = next(spool.glob("*.jsonl"))
    collector.db.execute("UPDATE offsets SET archived=1")
    collector.db.commit()
    with stream.open("ab") as output:
        output.write(b"{}\n")
    collector.rotate(stream.stat().st_mtime, 30)
    assert stream.exists()  # Contenido distinto al entregado: nunca se borra.
    with pytest.raises(ValueError, match="audit.archived_stream_reappeared"):
        collector.collect_once()
    collector.db.close()


def test_existing_state_without_archived_column_is_extended(pipeline, tmp_path):
    import sqlite3

    _, factory, _, _, _ = pipeline
    database = tmp_path / "state" / "offsets.sqlite3"
    database.parent.mkdir(parents=True, exist_ok=True)
    legacy = sqlite3.connect(database)
    legacy.execute("CREATE TABLE offsets (file TEXT PRIMARY KEY, position INTEGER, sequence INTEGER, digest TEXT)")
    legacy.commit()
    legacy.close()
    collector = factory()
    assert "archived" in {row[1] for row in collector.db.execute("PRAGMA table_info(offsets)")}
    collector.db.close()


def test_spool_retention_defaults_to_shortest_plan(monkeypatch):
    from scripts.audit_collector import spool_retention_days

    monkeypatch.delenv("AUDIT_SPOOL_RETENTION_DAYS", raising=False)
    assert spool_retention_days() == 30
    monkeypatch.setenv("AUDIT_SPOOL_RETENTION_DAYS", "0")
    with pytest.raises(ValueError):
        spool_retention_days()
