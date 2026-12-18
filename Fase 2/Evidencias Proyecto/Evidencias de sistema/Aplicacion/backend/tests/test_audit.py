"""TRV-07: integridad, privacidad, concurrencia y límites de persistencia."""

import asyncio
import copy
import json
import logging
import subprocess
import sys
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from sqlalchemy import text, update

from app import audit
from app.audit import (
    AuditContext,
    AuditWriter,
    current,
    emit,
    set_actor,
    system_context,
    verify_event,
)
from app.logging_config import JSONFormatter
from app.middleware.audit import AuditMiddleware
from app.middleware.request_id import RequestIDMiddleware
from app.models import Role


@pytest.fixture
def events(monkeypatch):
    captured = []

    class Capture(logging.Handler):
        def emit(self, record):
            if hasattr(record, "audit_event"):
                captured.append(record.audit_event)

    handler = Capture()
    audit.logger.addHandler(handler)
    monkeypatch.setattr(audit, "_writer", AuditWriter())
    token = current.set(None)
    try:
        yield captured
    finally:
        audit.logger.removeHandler(handler)
        current.reset(token)


@pytest.fixture
def signing_key(tmp_path):
    key = Ed25519PrivateKey.generate()
    path = tmp_path / "signing.pem"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                     serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    return key, path


def test_signed_spool_detects_content_and_key_substitution(tmp_path, signing_key):
    key, path = signing_key
    writer = AuditWriter(str(tmp_path / "spool"), str(path), required=True)
    one = writer.write({"event_id": str(uuid4()), "action": "auth.login", "outcome": "success"})
    two = writer.write({"event_id": str(uuid4()), "action": "auth.logout", "outcome": "success"})
    verify_event(one, key.public_key())
    verify_event(two, key.public_key())
    assert two["integrity"]["previous_hash"] == one["integrity"]["payload_sha256"]
    assert two["integrity"]["sequence"] == 2
    records = [json.loads(line) for line in next((tmp_path / "spool").glob("*.jsonl")).read_text().splitlines()]
    assert records == [one, two]
    modified = copy.deepcopy(one)
    modified["outcome"] = "denied"
    with pytest.raises(ValueError, match="modified"):
        verify_event(modified, key.public_key())
    with pytest.raises(ValueError, match="untrusted"):
        verify_event(one, Ed25519PrivateKey.generate().public_key())


def test_required_audit_rejects_unsigned_setup(tmp_path):
    with pytest.raises(ValueError, match="requerida"):
        AuditWriter(str(tmp_path), required=True)


def test_failed_fsync_does_not_leave_duplicate_sequence(tmp_path, signing_key, monkeypatch):
    key, private = signing_key
    writer = AuditWriter(str(tmp_path / "spool"), str(private), required=True)
    real_fsync = audit.os.fsync
    attempts = 0

    def fail_once(descriptor):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("DISK_SENTINEL")
        return real_fsync(descriptor)

    monkeypatch.setattr(audit.os, "fsync", fail_once)
    with pytest.raises(OSError):
        writer.write({"event_id": str(uuid4())})
    event = writer.write({"event_id": str(uuid4())})
    records = next((tmp_path / "spool").glob("*.jsonl")).read_text().splitlines()
    assert len(records) == 1
    assert event["integrity"]["sequence"] == 1
    verify_event(json.loads(records[0]), key.public_key())


def test_clean_application_import_has_no_circular_dependency():
    subprocess.run([sys.executable, "-c", "from app.main import app; assert app.title"],
                   check=True, timeout=30, capture_output=True)


def test_websocket_handshake_and_close_exclude_ticket_and_messages(events):
    app = FastAPI()
    app.add_middleware(AuditMiddleware)

    @app.websocket("/ws/{user_id}")
    async def socket(websocket: WebSocket, user_id: str):
        if websocket.query_params.get("ticket") != "VALID_TICKET_SENTINEL":
            await websocket.close(code=1008)
            return
        set_actor(user_id, "DEVELOPER", "websocket_ticket")
        await websocket.accept()
        await websocket.receive_text()
        await websocket.close(code=1000)

    uid = str(uuid4())
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws/{uid}?ticket=VALID_TICKET_SENTINEL") as socket:
            socket.send_text("MESSAGE_SENTINEL")
            assert socket.receive()["code"] == 1000
    assert {event["action"] for event in events} == {"websocket.connect", "websocket.close"}
    assert all(event["actor"]["id"] == uid and event["request_id"] for event in events)
    assert "SENTINEL" not in json.dumps(events)


def test_metadata_allowlist_and_disk_failure_are_explicit(events, monkeypatch, tmp_path):
    emit("auth.logout", "success", password="PASSWORD_SENTINEL", fcm_token="FCM_SENTINEL",
         reason="password=PASSWORD_SENTINEL", changes=[{"type": "users", "id": str(uuid4()),
                                                       "operation": "update", "password": "SECRET"}])
    encoded = json.dumps(events)
    assert "SENTINEL" not in encoded and "SECRET" not in encoded
    assert events[0]["details"]["reason"] == "unknown"
    writer = AuditWriter(str(tmp_path))
    monkeypatch.setattr(audit, "_writer", writer)
    monkeypatch.setattr(writer, "write", lambda _: (_ for _ in ()).throw(OSError("SECRET_DISK_ERROR")))
    emit("auth.logout", "success")  # No excepción: no falsear logout ya revocado.
    assert audit.audit_health() == "error"
    assert len(events) == 1


def test_background_has_system_actor_and_origin_correlation(events):
    uid = str(uuid4())
    token = current.set(AuditContext(request_id="origin-1"))
    try:
        set_actor(uid, "DEVELOPER")
        with system_context("push.delivery"):
            emit("push.delivery", "simulated", delivery="simulated")
        emit("http.logout", "success")
    finally:
        current.reset(token)
    assert events[0]["actor"]["type"] == "system"
    assert events[0]["request_id"] == "origin-1"
    assert events[1]["actor"]["id"] == uid


def test_technical_logs_exclude_exception_values_and_access_paths():
    try:
        raise ValueError("SQL secret parameter EXCEPTION_SENTINEL")
    except ValueError:
        record = logging.LogRecord("app", logging.ERROR, __file__, 1,
                                   "password=%s", ("PASSWORD_SENTINEL",), sys.exc_info())
    output = JSONFormatter().format(record)
    assert "SENTINEL" not in output
    assert "ValueError" in output and "Traceback" in output
    access = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                               "%s", ("/api/invitations/PATH_SENTINEL?ticket=QUERY_SENTINEL",), None)
    assert "SENTINEL" not in JSONFormatter().format(access)


def _app():
    app = FastAPI()
    app.add_middleware(CORSMiddleware, allow_origins=["http://web"], allow_methods=["*"])
    app.add_middleware(AuditMiddleware)
    app.add_middleware(RequestIDMiddleware)

    @app.get("/users/{user_id}")
    async def example(user_id: str):
        set_actor(user_id, "DEVELOPER")
        await asyncio.sleep(0)
        return {"ok": True}

    @app.get("/error/{status_code}")
    async def error(status_code: int):
        raise HTTPException(status_code=status_code, detail="DETAIL_SENTINEL")

    @app.get("/boom")
    async def boom():
        raise RuntimeError("EXCEPTION_SENTINEL")

    @app.get("/stream-error")
    async def stream_error():
        async def body():
            yield b"first chunk"
            raise RuntimeError("STREAM_SENTINEL")
        return StreamingResponse(body())

    @app.get("/invitations/{token}")
    async def invitation(token: str):
        return {"ok": True}

    from app.main import general_exception_handler
    app.add_exception_handler(Exception, general_exception_handler)

    return app


async def test_stream_failure_preserves_status_already_sent_to_client(events):
    transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
        reply = await client.get("/stream-error")
    assert reply.status_code == 200
    assert events[-1]["outcome"] == "error"
    assert events[-1]["http"]["status"] == reply.status_code


async def test_explicit_textual_dml_is_audited_without_sql_or_parameters(events, db_session):
    role = Role(name="AUDIT_SQL")
    db_session.add(role)
    await db_session.commit()
    token = current.set(AuditContext(request_id="textual-dml"))
    try:
        statement = text("UPDATE roles SET description = :value WHERE name = :name").execution_options(
            audit_resource_type="roles", audit_operation="bulk_update",
        )
        await db_session.execute(statement, {"value": "SQL_SENTINEL", "name": "AUDIT_SQL"})
        await db_session.commit()
        assert events[-1]["details"]["changes"][0]["type"] == "roles"
        assert events[-1]["details"]["changes"][0]["affected_rows"] == 1
        assert "SENTINEL" not in json.dumps(events) and "UPDATE roles" not in json.dumps(events)
        events.clear()
        await db_session.execute(update(Role).where(Role.id == uuid4()).values(description="nothing"))
        await db_session.commit()
        assert events == []
    finally:
        current.reset(token)


async def test_concurrent_requests_cors_and_failures_do_not_leak_context(events):
    transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
    ids = [str(uuid4()), str(uuid4())]
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
        replies = await asyncio.gather(*[
            client.get(f"/users/{uid}", headers={"X-Request-ID": f"request-{i}",
                                               "X-Forwarded-For": "203.0.113.99"})
            for i, uid in enumerate(ids)
        ])
        for status in (401, 403, 422, 429):
            assert (await client.get(f"/error/{status}")).status_code == status
        boom = await client.get("/boom", headers={"X-Request-ID": "audit-500"})
        assert boom.status_code == 500
        assert boom.headers["X-Request-ID"] == boom.json()["request_id"] == "audit-500"
        assert (await client.get("/UNKNOWN_PATH_SENTINEL?token=QUERY_SENTINEL")).status_code == 404
        # Even a UUID-shaped token must not become a resource id.
        secret_token = str(uuid4())
        await client.get(f"/invitations/{secret_token}")
        preflight = await client.options("/users/anything", headers={
            "Origin": "http://web", "Access-Control-Request-Method": "GET",
        })
        assert preflight.status_code == 200 and preflight.headers.get("X-Request-ID")
    requests = {e["request_id"]: e for e in events}
    for i, uid in enumerate(ids):
        event = requests[f"request-{i}"]
        assert event["actor"]["id"] == uid
        assert event["resource"]["id"] == uid
        assert event["source"]["ip"] == "127.0.0.1"  # Ignore forged XFF without a trusted proxy.
        assert replies[i].headers["X-Request-ID"] == f"request-{i}"
    encoded = json.dumps(events)
    assert "SENTINEL" not in encoded and secret_token not in encoded
    assert sum(e["http"]["status"] == 500 for e in events) == 1
    assert all(e["actor"]["type"] == "anonymous" for e in events if e["http"]["status"] >= 400)


async def test_commit_is_reported_and_rollback_does_not_report_success(events, db_session):
    token = current.set(AuditContext(request_id="transaction-1"))
    try:
        role = Role(name="AUDIT_TEST", description="VALUES_SENTINEL")
        db_session.add(role)
        await db_session.flush()
        await db_session.rollback()
        await db_session.commit()
        assert events == []
        role = Role(name="AUDIT_TEST", description="VALUES_SENTINEL")
        db_session.add(role)
        await db_session.commit()
        assert len(events) == 1
        assert events[0]["details"]["changes"] == [
            {"type": "roles", "id": str(role.id), "operation": "create"},
        ]
        await db_session.execute(update(Role).where(Role.id == role.id).values(description="BULK_SENTINEL"))
        await db_session.commit()
        assert events[-1]["details"]["changes"][0]["operation"] == "bulk_update"
        assert "SENTINEL" not in json.dumps(events)
    finally:
        current.reset(token)


async def test_scheduled_push_copies_initiator_and_keeps_system_actor(events, monkeypatch):
    from app.services import push_service
    uid = str(uuid4())
    started, release = asyncio.Event(), asyncio.Event()

    async def deliver(ids):
        started.set()
        await release.wait()
        assert current.get().actor["type"] == "system"
        return {"error": 1}

    monkeypatch.setattr(push_service, "deliver_push", deliver)
    context = AuditContext(request_id="scheduled-push")
    token = current.set(context)
    try:
        set_actor(uid, "DEVELOPER")
        push_service.schedule_push([uuid4()])
        await started.wait()
        set_actor(str(uuid4()), "ADMIN")  # Must not change the captured initiator.
        release.set()
        await push_service.drain_pending_push()
    finally:
        current.reset(token)
    assert events[0]["details"]["initiator_id"] == uid
    assert events[-1]["outcome"] == "partial"
    assert all(event["actor"]["type"] == "system" and event["request_id"] == "scheduled-push"
               for event in events)


@pytest.mark.parametrize("nested_commit,outer_commit", [(True, False), (False, True), (True, True)])
async def test_savepoints_only_report_changes_when_outer_transaction_commits(
    events, db_session, nested_commit, outer_commit,
):
    token = current.set(AuditContext(request_id="savepoint-1"))
    try:
        outer = Role(name="AUDIT_OUTER")
        db_session.add(outer)
        await db_session.flush()
        nested = await db_session.begin_nested()
        inner = Role(name="AUDIT_INNER")
        db_session.add(inner)
        await db_session.flush()
        await (nested.commit() if nested_commit else nested.rollback())
        assert events == [], "SAVEPOINT release is not a durable commit"
        await (db_session.commit() if outer_commit else db_session.rollback())
        changes = [change for event in events for change in event["details"]["changes"]]
        assert {change["id"] for change in changes} == (
            {str(outer.id), *([str(inner.id)] if nested_commit else [])} if outer_commit else set()
        )
    finally:
        current.reset(token)


async def test_large_commit_is_batched_without_silently_losing_resources(events, db_session):
    token = current.set(AuditContext(request_id="large-commit"))
    try:
        roles = [Role(name=f"AUDIT_{i}") for i in range(121)]
        db_session.add_all(roles)
        await db_session.commit()
        changes = [change for event in events for change in event["details"]["changes"]]
        assert {change["id"] for change in changes} == {str(role.id) for role in roles}
        assert all(event["details"]["change_count"] == 121 for event in events)
        assert current.get().commits == 1
    finally:
        current.reset(token)
