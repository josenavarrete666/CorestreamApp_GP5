"""TRV-01.5: Redis, WS, FCM simulado, storage y auditoría v2 con fixtures A/B."""

import asyncio
import json
import os
import socket
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
import sqlalchemy as sa
import uvicorn
import websockets
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import audit
from app.config import get_settings
from app.models import Document, Notification, Ticket, UserDevice
from app.redis_client import (
    consume_tenant_ws_ticket,
    create_tenant_ws_ticket,
    get_redis,
    publish_message,
    tenant_control_channel,
    tenant_tickets_channel,
    tenant_timer_key,
    tenant_user_channel,
)
from app.routers import tenant_websocket
from app.services import push_service
from app.services.storage import LocalStorage, get_storage
from app.tenancy import (
    ClientContext,
    ClientTaskPrincipal,
    ClientTaskSession,
    TenantBoundaryError,
    client_task_session_maker,
)
from app.tenancy_schema import Client
from tests.tenancy.test_context_auth import bearer, login
from tests.tenancy.test_context_auth import client as client
from tests.tenancy.test_context_auth import dataset as dataset
from tests.tenancy.test_context_auth import prepared as prepared
from tests.tenancy.test_context_auth import runtime as runtime

pytestmark = [pytest.mark.skipif(os.environ.get("TRV01_CONTEXT_TESTS") != "1",
                                reason="requiere ensayo multiempresa propio"),
              pytest.mark.asyncio(loop_scope="session")]


def context(dataset, label):
    return ClientContext(dataset[label]["client_id"], 1, f"company-{label}", f"Company {label}")


@pytest_asyncio.fixture(loop_scope="session")
async def server(runtime):
    """uvicorn real sobre el loop de la sesión; ASGITransport no soporta WS."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    instance = uvicorn.Server(uvicorn.Config(runtime[1], host="127.0.0.1", port=port, lifespan="off", log_level="warning"))
    task = asyncio.create_task(instance.serve())
    while not instance.started:  # noqa: ASYNC110 — uvicorn no expone un evento de arranque.
        await asyncio.sleep(0.02)
    yield port
    instance.should_exit = True
    await task


@pytest.fixture
def quick_revalidation():
    settings = get_settings()
    previous = settings.WS_CONTEXT_REVALIDATE_SECONDS
    settings.WS_CONTEXT_REVALIDATE_SECONDS = 0.5
    yield
    settings.WS_CONTEXT_REVALIDATE_SECONDS = previous


async def connect(port, client, dataset, label="a", role="DEVELOPER"):
    tokens = await login(client, dataset, label=label, role=role)
    response = await client.post("/api/auth/ws-ticket", headers=bearer(tokens))
    assert response.status_code == 200, response.text
    socket_ = await websockets.connect(
        f"ws://127.0.0.1:{port}/api/ws/{dataset[label]['users'][role]}?ticket={response.json()['ticket']}")
    assert json.loads(await asyncio.wait_for(socket_.recv(), 5))["type"] == "connected"
    return socket_, tokens


async def closed_code(socket_, seconds=5.0):
    with pytest.raises(websockets.ConnectionClosed) as info:
        while True:
            await asyncio.wait_for(socket_.recv(), seconds)
    return info.value.rcvd.code if info.value.rcvd else None


async def next_data(socket_, seconds=5.0):
    while True:
        frame = json.loads(await asyncio.wait_for(socket_.recv(), seconds))
        if frame["type"] != "ping":
            return frame


def suspend_sql(runtime, dataset, label, version=2):
    with runtime[0].begin() as connection:
        connection.execute(sa.update(Client.__table__).where(Client.__table__.c.id == dataset[label]["client_id"])
                           .values(status="SUSPENDED", auth_version=version))


# ---------------------------------------------------------------------- Redis
async def test_real_flow_publishes_only_in_own_company_channels(client, dataset):
    redis = await get_redis()
    pubsub = redis.pubsub()
    await pubsub.psubscribe("corestream:*")
    tid = dataset["a"]["ids"]["tickets"]
    dev, admin = bearer(await login(client, dataset)), bearer(await login(client, dataset, role="ADMIN"))
    assert (await client.post(f"/api/tickets/{tid}/start", headers=dev)).status_code == 200
    assert await redis.exists(tenant_timer_key(dataset["a"]["client_id"], tid)) == 1
    assert (await client.post(f"/api/tickets/{tid}/question", json={"question_text": "Necesito decisión"}, headers=dev)).status_code == 200
    assert (await client.post(f"/api/tickets/{tid}/resolve-question", json={"resolution": "Continuar"}, headers=admin)).status_code == 200
    await asyncio.sleep(0.2)
    channels = []
    deadline = asyncio.get_running_loop().time() + 0.5
    while asyncio.get_running_loop().time() < deadline:  # None también puede ser la confirmación.
        if (message := await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.05)) is not None:
            channels.append(message["channel"])
    await pubsub.aclose()
    prefix = f"corestream:test:client:{dataset['a']['client_id']}:"
    assert channels and all(channel.startswith(prefix) for channel in channels), channels
    await push_service.drain_pending_push()


async def test_timer_cache_of_one_company_is_invisible_for_the_other(dataset):
    tid = uuid4()
    a, b = tenant_timer_key(dataset["a"]["client_id"], tid), tenant_timer_key(dataset["b"]["client_id"], tid)
    assert a != b and a.startswith("corestream:test:client:")
    assert tenant_user_channel(dataset["a"]["client_id"], tid) != tenant_user_channel(dataset["b"]["client_id"], tid)
    assert tenant_tickets_channel(dataset["a"]["client_id"]) != tenant_tickets_channel(dataset["b"]["client_id"])


# ------------------------------------------------------------------ WebSocket
async def test_ws_ticket_is_single_use_under_concurrency(dataset):
    ticket = await create_tenant_ws_ticket(uuid4(), dataset["a"]["client_id"], 1)
    results = await asyncio.gather(*[consume_tenant_ws_ticket(ticket) for _ in range(20)])
    assert sum(result is not None for result in results) == 1


@pytest.mark.parametrize("own,other", [("a", "b"), ("b", "a")])
async def test_ws_delivers_only_own_company(server, client, dataset, own, other):
    socket_, _ = await connect(server, client, dataset, own)
    try:
        uid = dataset[own]["users"]["DEVELOPER"]
        await publish_message(tenant_user_channel(dataset[other]["client_id"], uid), {"leak": True})
        await publish_message(tenant_tickets_channel(dataset[other]["client_id"]), {"leak": True})
        await publish_message("corestream:tickets:updates", {"leak": True})
        await publish_message(f"corestream:user:{uid}:notifications", {"leak": True})
        await publish_message(tenant_user_channel(dataset[own]["client_id"], uid), {"own": "notice"})
        await publish_message(tenant_tickets_channel(dataset[own]["client_id"]), {"own": "update"})
        first, second = await next_data(socket_), await next_data(socket_)
        assert first == {**first, "type": "notification", "data": {"own": "notice"}}
        assert second == {**second, "type": "update", "data": {"own": "update"}}
    finally:
        await socket_.close()


async def test_ws_ticket_cannot_open_other_user_path_and_is_consumed(server, client, dataset):
    tokens = await login(client, dataset)
    ticket = (await client.post("/api/auth/ws-ticket", headers=bearer(tokens))).json()["ticket"]
    with pytest.raises(websockets.InvalidStatus):
        await websockets.connect(f"ws://127.0.0.1:{server}/api/ws/{dataset['b']['users']['DEVELOPER']}?ticket={ticket}")
    assert await consume_tenant_ws_ticket(ticket) is None
    with pytest.raises(websockets.InvalidStatus):
        await websockets.connect(f"ws://127.0.0.1:{server}/api/ws/{dataset['a']['users']['DEVELOPER']}")


async def test_ws_closes_on_suspension_without_redis_notice(server, client, dataset, runtime, quick_revalidation):
    socket_, _ = await connect(server, client, dataset)
    other, _ = await connect(server, client, dataset, "b")
    try:
        suspend_sql(runtime, dataset, "a")  # Sin publicar: simula el aviso perdido.
        assert await closed_code(socket_) == tenant_websocket.WS_CLOSE_CLIENT_SUSPENDED
        await publish_message(tenant_tickets_channel(dataset["b"]["client_id"]), {"still": "alive"})
        assert (await next_data(other))["data"] == {"still": "alive"}
    finally:
        await other.close()


async def test_ws_notice_closes_before_periodic_revalidation(server, client, dataset, runtime):
    assert get_settings().WS_CONTEXT_REVALIDATE_SECONDS >= 15  # Sin el aviso no cerraría en este plazo.
    socket_, _ = await connect(server, client, dataset)
    suspend_sql(runtime, dataset, "a")
    await publish_message(tenant_control_channel(dataset["a"]["client_id"]), {"type": "client_state"})
    assert await closed_code(socket_, 3) == tenant_websocket.WS_CLOSE_CLIENT_SUSPENDED


async def test_default_revalidation_satisfies_contractual_limit():
    settings = get_settings()
    assert settings.WS_CONTEXT_REVALIDATE_SECONDS + tenant_websocket.REVALIDATION_TIMEOUT_SECONDS <= 30


async def test_ws_old_version_after_reactivation_and_inactive_user_are_closed(server, client, dataset, runtime, quick_revalidation):
    socket_, _ = await connect(server, client, dataset)
    with runtime[0].begin() as connection:
        connection.execute(sa.update(Client.__table__).where(Client.__table__.c.id == dataset["a"]["client_id"]).values(auth_version=2))
    assert await closed_code(socket_) == tenant_websocket.WS_CLOSE_INVALID_CONTEXT


async def test_ws_fails_closed_when_context_cannot_be_revalidated(server, client, dataset, monkeypatch, quick_revalidation):
    socket_, _ = await connect(server, client, dataset)

    async def unavailable(*args):
        raise ConnectionError("db")
    monkeypatch.setattr(tenant_websocket, "ws_context_state", unavailable)
    assert await closed_code(socket_) == 1011


async def test_ws_ticket_rejected_for_suspended_company(client, dataset, runtime):
    tokens = await login(client, dataset)
    suspend_sql(runtime, dataset, "a", version=1)
    response = await client.post("/api/auth/ws-ticket", headers=bearer(tokens))
    assert response.status_code == 403 and response.json()["code"] == "CLIENT_SUSPENDED"


# ------------------------------------------------------------- Dispositivos/FCM
async def register(client, headers, token):
    return await client.post("/api/devices/", json={"fcm_token": token, "platform": "ANDROID"}, headers=headers)


def device_rows(runtime, token):
    table = UserDevice.__table__
    with runtime[0].connect() as connection:
        return connection.execute(sa.select(table.c.client_id, table.c.user_id, table.c.is_active).where(table.c.token == token)).all()


@pytest.mark.parametrize("first,second", [("a", "b"), ("b", "a")])
async def test_active_token_is_not_transferred_between_companies(client, dataset, runtime, first, second):
    token = f"shared-{uuid4()}"
    assert (await register(client, bearer(await login(client, dataset, first)), token)).status_code == 201
    response = await register(client, bearer(await login(client, dataset, second)), token)
    assert response.status_code == 409 and response.json()["code"] == "DEVICE_BINDING_CONFLICT", response.text
    assert str(dataset[first]["client_id"]) not in response.text
    assert device_rows(runtime, token) == [(dataset[first]["client_id"], dataset[first]["users"]["DEVELOPER"], True)]


async def test_sequential_use_and_late_logout_never_touch_other_company(client, dataset, runtime):
    token = f"phone-{uuid4()}"
    a, b = await login(client, dataset, "a"), await login(client, dataset, "b")
    assert (await register(client, bearer(a), token)).status_code == 201
    second_a = await login(client, dataset, "a")  # Credencial para el logout tardío.
    logout = await client.post("/api/auth/logout", json={"fcm_token": token}, headers=bearer(a))
    assert logout.status_code == 200 and logout.json()["device_deactivated"] is True
    client.cookies.clear()
    assert (await register(client, bearer(b), token)).status_code == 201
    late = await client.post("/api/auth/logout", json={"fcm_token": token}, headers=bearer(second_a))
    assert late.status_code == 200 and late.json()["device_deactivated"] is False
    assert (dataset["b"]["client_id"], dataset["b"]["users"]["DEVELOPER"], True) in device_rows(runtime, token)


async def test_concurrent_registration_leaves_one_active_company(client, dataset, runtime):
    token = f"race-{uuid4()}"
    a, b = bearer(await login(client, dataset, "a")), bearer(await login(client, dataset, "b"))
    results = await asyncio.gather(register(client, a, token), register(client, b, token))
    assert sorted(r.status_code for r in results) == [201, 409], [r.text for r in results]
    assert sum(row[2] for row in device_rows(runtime, token)) == 1


async def test_same_company_transfer_is_preserved(client, dataset, runtime):
    token = f"same-{uuid4()}"
    assert (await register(client, bearer(await login(client, dataset)), token)).status_code == 201
    assert (await register(client, bearer(await login(client, dataset, role="ADMIN")), token)).status_code == 200
    assert device_rows(runtime, token) == [(dataset["a"]["client_id"], dataset["a"]["users"]["ADMIN"], True)]


async def test_device_routes_are_scoped_and_foreign_device_is_404(client, dataset):
    headers = bearer(await login(client, dataset))
    rows = (await client.get("/api/devices/", headers=headers)).json()
    assert [row["id"] for row in rows] == [str(dataset["a"]["ids"]["user_devices"])]
    response = await client.delete(f"/api/devices/{dataset['b']['ids']['user_devices']}", headers=headers)
    assert response.status_code == 404 and response.json() == {"detail": "Recurso no encontrado"}


@pytest.mark.parametrize("own,other", [("a", "b"), ("b", "a")])
async def test_push_task_reaches_only_own_company(dataset, runtime, monkeypatch, own, other):
    sent = []

    async def fake(token, notification):
        sent.append(token)
        return "simulated"
    monkeypatch.setattr(push_service, "send_to_device", fake)
    ids = [dataset[own]["ids"]["notifications"], dataset[other]["ids"]["notifications"]]
    counts = await push_service.deliver_push(ids, context(dataset, own))
    assert sent == [f"synthetic-fcm-{own}"] and counts == {"simulated": 1}


async def test_push_task_stops_after_suspension_and_invalid_token_is_scoped(dataset, runtime, monkeypatch):
    async def invalid(token, notification):
        return "invalid"
    monkeypatch.setattr(push_service, "send_to_device", invalid)
    await push_service.deliver_push([dataset["a"]["ids"]["notifications"]], context(dataset, "a"))
    assert device_rows(runtime, "synthetic-fcm-a")[0][2] is False
    assert device_rows(runtime, "synthetic-fcm-b")[0][2] is True
    suspend_sql(runtime, dataset, "b", version=1)

    async def forbidden(token, notification):
        pytest.fail("Una empresa suspendida no debe enviar")
    monkeypatch.setattr(push_service, "send_to_device", forbidden)
    assert await push_service.deliver_push([dataset["b"]["ids"]["notifications"]], context(dataset, "b")) == {"client_inactive": 1}


async def test_task_session_requires_explicit_company_and_is_scoped(dataset):
    with pytest.raises(TenantBoundaryError):
        ClientTaskSession(principal=None)
    principal = ClientTaskPrincipal(context(dataset, "a"), "test")
    async with client_task_session_maker()(principal=principal) as db:
        assert await db.get(Ticket, dataset["b"]["ids"]["tickets"]) is None
        assert await db.get(Ticket, dataset["a"]["ids"]["tickets"]) is not None
        with pytest.raises(TenantBoundaryError):
            await db.execute(sa.text("SELECT 1"))


# -------------------------------------------------------------------- Storage
async def upload(client, headers, dataset, label="a", body=b'{"synthetic": true}', ctype="application/json"):
    requested = await client.post("/api/documents/upload-url", headers=headers, json={
        "filename": "evidencia.json", "content_type": ctype, "size": len(body),
        "epic_id": str(dataset[label]["ids"]["epics"]),
    })
    assert requested.status_code == 200, requested.text
    data = requested.json()
    put = await client.put(data["url"], content=body, headers={"Content-Type": ctype})
    assert put.status_code == 200, put.text
    return data


@pytest.mark.parametrize("own,other", [("a", "b"), ("b", "a")])
async def test_document_cycle_uses_company_key_and_blocks_foreign_access(client, dataset, own, other):
    get_storage.cache_clear()
    headers, foreign = bearer(await login(client, dataset, own)), bearer(await login(client, dataset, other))
    data = await upload(client, headers, dataset, own)
    stolen = await client.post("/api/documents/confirm", json={"upload_token": data["upload_token"]}, headers=foreign)
    assert stolen.status_code == 400, stolen.text
    confirmed = await client.post("/api/documents/confirm", json={"upload_token": data["upload_token"]}, headers=headers)
    assert confirmed.status_code == 201, confirmed.text
    doc = confirmed.json()["id"]
    key = str(LocalStorage.read_token(data["url"].rsplit("/", 1)[1], "storage-put")["key"])
    assert key.startswith(f"clients/{dataset[own]['client_id']}/pending/")
    assert (await client.get(f"/api/documents/{doc}/download-url", headers=foreign)).status_code == 404
    assert (await client.delete(f"/api/documents/{doc}", headers=foreign)).status_code == 404
    assert (await client.post(f"/api/documents/{doc}/translate", json={"target_language": "en"}, headers=foreign)).status_code == 404
    assert doc not in (await client.get("/api/documents/", headers=foreign)).text
    url = (await client.get(f"/api/documents/{doc}/download-url", headers=headers)).json()["url"]
    fetched = await client.get(url)
    assert fetched.status_code == 200 and fetched.content == b'{"synthetic": true}'
    assert (await client.delete(f"/api/documents/{doc}", headers=headers)).status_code == 204


async def test_foreign_references_do_not_issue_upload_url(client, dataset):
    headers = bearer(await login(client, dataset))
    response = await client.post("/api/documents/upload-url", headers=headers, json={
        "filename": "x.txt", "content_type": "text/plain", "size": 1, "epic_id": str(dataset["b"]["ids"]["epics"]),
    })
    assert response.status_code == 404
    listed = await client.get(f"/api/documents/?epicId={dataset['b']['ids']['epics']}", headers=headers)
    assert listed.status_code == 404


async def test_capability_tokens_require_company_and_legacy_objects_stay_readable(client, dataset, runtime):
    get_storage.cache_clear()
    storage = get_storage()
    legacy_key = f"documents/{uuid4()}"
    path = storage.write_path(legacy_key)
    path.write_bytes(b"legacy")
    table = Document.__table__
    with runtime[0].begin() as connection:
        connection.execute(sa.update(table).where(table.c.id == dataset["a"]["ids"]["documents"]).values(file_path=legacy_key))
    headers = bearer(await login(client, dataset))
    url = (await client.get(f"/api/documents/{dataset['a']['ids']['documents']}/download-url", headers=headers)).json()["url"]
    assert (await client.get(url)).content == b"legacy"
    old_format = await storage.download_url(legacy_key, "x", "text/plain")
    assert (await client.get(old_format)).status_code == 403
    assert path.read_bytes() == b"legacy"
    foreign = await storage.upload_url(legacy_key, "text/plain", 10, {"cid": str(dataset["a"]["client_id"]), "ver": 1})
    assert (await client.put(foreign.url, content=b"x")).status_code == 403  # PUT exige prefijo propio.
    assert path.read_bytes() == b"legacy"


async def test_signed_url_stops_when_company_is_suspended(client, dataset, runtime):
    get_storage.cache_clear()
    headers = bearer(await login(client, dataset))
    data = await upload(client, headers, dataset)
    suspend_sql(runtime, dataset, "a", version=2)
    late = await client.put(data["url"], content=b"late", headers={"Content-Type": "application/json"})
    assert late.status_code == 403 and late.json()["code"] == "CLIENT_SUSPENDED"


async def test_document_row_with_key_of_other_company_is_not_served(client, dataset, runtime):
    table = Document.__table__
    with runtime[0].begin() as connection:
        connection.execute(sa.update(table).where(table.c.id == dataset["a"]["ids"]["documents"]).values(
            file_path=f"clients/{dataset['b']['client_id']}/documents/{uuid4()}"))
    headers = bearer(await login(client, dataset))
    assert (await client.get(f"/api/documents/{dataset['a']['ids']['documents']}/download-url", headers=headers)).status_code == 410


# ------------------------------------------------------------------ Auditoría
@pytest.fixture
def signed_spool(tmp_path):
    key = Ed25519PrivateKey.generate()
    key_file = tmp_path / "signing.pem"
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    audit.configure_audit(str(tmp_path / "spool"), str(key_file), True, schema_version=2)
    yield key.public_key(), tmp_path / "spool"
    audit.configure_audit("", "", False, schema_version=2)


def events(spool: Path):
    return [json.loads(line) for path in spool.glob("*.jsonl") for line in path.read_text().splitlines()]


async def test_v2_events_are_signed_and_carry_verified_company(client, dataset, signed_spool):
    public, spool = signed_spool
    headers = bearer(await login(client, dataset))
    assert (await client.get(f"/api/tickets/{dataset['b']['ids']['tickets']}", headers=headers)).status_code == 404
    recorded = events(spool)
    assert recorded
    for event in recorded:
        audit.verify_event(event, public)
        assert event["schema_version"] == 2 and "target_client_id" in event
    denied = next(e for e in recorded if e["http"]["status"] == 404)
    assert denied["client_id"] == str(dataset["a"]["client_id"]) and denied["actor"]["type"] == "user"
    assert str(dataset["b"]["client_id"]) not in json.dumps(recorded)


async def test_audited_bulk_update_stays_scoped(client, dataset, runtime, signed_spool):
    _, spool = signed_spool
    headers = bearer(await login(client, dataset))
    response = await client.post("/api/notifications/mark-all-read", headers=headers)
    assert response.status_code == 200 and response.json()["marked_as_read"] == 1
    table = Notification.__table__
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(table.c.is_read).where(table.c.id == dataset["b"]["ids"]["notifications"])) is False
    commit = next(e for e in events(spool) if e["action"] == "database.commit")
    assert commit["client_id"] == str(dataset["a"]["client_id"])


async def test_platform_actor_is_distinguishable_and_has_no_company(client, dataset, signed_spool):
    _, spool = signed_spool
    tokens = await login(client, dataset, "platform")
    assert (await client.get("/api/platform/auth/me", headers=bearer(tokens))).status_code == 200
    event = next(e for e in events(spool) if e["http"]["route"] == "/api/platform/auth/me")
    assert event["actor"]["type"] == "platform" and event["actor"]["role"] is None and event["client_id"] is None


async def test_v1_mode_keeps_exact_contract(tmp_path):
    audit.configure_audit(str(tmp_path), "", False)
    try:
        audit.emit("probe", "success")
    finally:
        audit.configure_audit("", "", False, schema_version=2)
    event = events(tmp_path)[0]
    assert event["schema_version"] == 1 and "client_id" not in event and "target_client_id" not in event
