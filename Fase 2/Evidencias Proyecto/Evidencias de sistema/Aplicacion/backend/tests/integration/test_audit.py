"""Auditoría sobre la API real y PostgreSQL de integración (sin FCM real)."""

import json
import logging
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.routers import auth

from .conftest import DEV, DEV2


@pytest.fixture
def events():
    captured = []

    class Capture(logging.Handler):
        def emit(self, record):
            if hasattr(record, "audit_event"):
                captured.append(record.audit_event)

    handler = Capture()
    audit.logger.addHandler(handler)
    try:
        yield captured
    finally:
        audit.logger.removeHandler(handler)


async def test_login_identity_failure_and_rbac_have_safe_correlated_events(client, events):
    login = await client.post("/api/auth/login", json={"email": DEV["email"], "password": DEV["password"]},
                              headers={"X-Request-ID": "audit-login"})
    assert login.status_code == 200
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    profile = (await client.get("/api/auth/me", headers=headers)).json()
    await client.post("/api/auth/login", json={"email": DEV["email"], "password": "PASSWORD_SENTINEL"},
                      headers={"X-Request-ID": "audit-invalid"})
    denied = await client.get("/api/users/", headers={**headers, "X-Request-ID": "audit-denied"})
    assert denied.status_code == 403
    request_events = {e["request_id"]: e for e in events if e["kind"] == "request"}
    assert request_events["audit-login"]["actor"]["id"] == profile["id"]
    assert request_events["audit-login"]["actor"]["role"] == "DEVELOPER"
    assert request_events["audit-login"]["http"]["route"] == "/api/auth/login"
    assert request_events["audit-invalid"]["actor"]["type"] == "anonymous"
    assert request_events["audit-invalid"]["outcome"] == "denied"
    assert request_events["audit-denied"]["actor"]["id"] == profile["id"]
    assert request_events["audit-denied"]["outcome"] == "denied"
    encoded = json.dumps(events)
    assert DEV["password"] not in encoded and "SENTINEL" not in encoded
    assert login.json()["access_token"] not in encoded
    client.cookies.clear()


async def test_device_transfer_and_delete_never_log_fcm_value(client, events, dev_headers, dev2_headers):
    secret = "FCM_SENTINEL_" + str(uuid4())
    registration = await client.post("/api/devices/", json={"fcm_token": secret, "platform": "ANDROID"},
                                     headers=dev_headers)
    assert registration.status_code == 201
    transferred = await client.post("/api/devices/", json={"fcm_token": secret, "platform": "ANDROID"},
                                    headers=dev2_headers)
    assert transferred.status_code == 200
    assert (await client.delete("/api/devices/" + transferred.json()["id"], headers=dev2_headers)).status_code == 204
    actions = [e["action"] for e in events]
    assert "device.register" in actions and "device.transfer" in actions and "device.delete" in actions
    assert secret not in json.dumps(events)


async def test_logout_keeps_revocation_when_device_cleanup_fails(client, events, monkeypatch):
    login = await client.post("/api/auth/login", json={"email": DEV["email"], "password": DEV["password"]})
    headers = {"Authorization": "Bearer " + login.json()["access_token"], "X-Request-ID": "partial-logout"}

    async def failed_cleanup(*args, **kwargs):
        raise RuntimeError("TOKEN_SENTINEL")

    monkeypatch.setattr(auth, "deactivate_device", failed_cleanup)
    response = await client.post("/api/auth/logout", headers=headers, json={"fcm_token": "FCM_SENTINEL"})
    assert response.status_code == 200 and response.json()["device_deactivated"] is False
    own = [e for e in events if e["request_id"] == "partial-logout"]
    assert any(e["action"] == "auth.access_revoke" and e["outcome"] == "success" for e in own)
    assert any(e["action"] == "device.deactivate" and e["outcome"] == "error" for e in own)
    request = next(e for e in own if e["kind"] == "request")
    assert request["http"]["status"] == 200 and request["outcome"] == "partial"
    assert (await client.get("/api/auth/me", headers=headers)).status_code == 401
    assert "SENTINEL" not in json.dumps(events)
    client.cookies.clear()


async def test_persisted_update_followed_by_response_failure_is_partial(client, events, monkeypatch, dev_headers):
    original = AsyncSession.refresh

    async def fail_after_commit(*args, **kwargs):
        raise RuntimeError("RESPONSE_SENTINEL")

    monkeypatch.setattr(AsyncSession, "refresh", fail_after_commit)
    response = await client.put("/api/auth/me", json={"full_name": "Audit persisted update"},
                                headers={**dev_headers, "X-Request-ID": "partial-update"})
    assert response.status_code == 400
    monkeypatch.setattr(AsyncSession, "refresh", original)
    profile = await client.get("/api/auth/me", headers=dev_headers)
    assert profile.json()["full_name"] == "Audit persisted update"
    own = [e for e in events if e["request_id"] == "partial-update"]
    assert any(e["action"] == "database.commit" and e["outcome"] == "success" for e in own)
    request = next(e for e in own if e["kind"] == "request")
    assert request["outcome"] == "partial" and request["details"]["commits"] >= 1
    assert "SENTINEL" not in json.dumps(events)


async def test_textual_reorder_and_savepoint_audit_postgresql_commit(client, events, epic, leader_headers):
    second = await client.post("/api/epics/", headers=leader_headers,
                               json={"application_id": epic["application_id"], "title": "Second audit epic"})
    assert second.status_code == 201
    # Establish distinct positions through the API instead of assuming that
    # creation assigned an index of 1 (the legacy create path can reuse 0).
    prepared = await client.patch(f"/api/epics/{second.json()['id']}/reorder",
                                  json={"new_index": 1}, headers=leader_headers)
    assert prepared.status_code == 200
    for index in (1, 0):
        request_id = f"audit-reorder-{index}"
        response = await client.patch(f"/api/epics/{epic['id']}/reorder", json={"new_index": index},
                                      headers={**leader_headers, "X-Request-ID": request_id})
        assert response.status_code == 200
        listing = await client.get(f"/api/epics/by-app/{epic['application_id']}", headers=leader_headers)
        assert next(item for item in listing.json() if item["id"] == epic["id"])["order_index"] == index
        own = [event for event in events if event["request_id"] == request_id]
        commits = [event for event in own if event["action"] == "database.commit"]
        assert len(commits) == 1
        assert sum(change["affected_rows"] for change in commits[0]["details"]["changes"]) == 2
        assert all(change["type"] == "epics" for change in commits[0]["details"]["changes"])
        request = next(event for event in own if event["kind"] == "request")
        assert request["details"]["commits"] == 1 and request["outcome"] == "success"


async def test_logout_audits_actual_subject_when_cookie_and_access_differ(client, events):
    first = await client.post("/api/auth/login", json={"email": DEV["email"], "password": DEV["password"]})
    first_headers = {"Authorization": "Bearer " + first.json()["access_token"]}
    first_id = (await client.get("/api/auth/me", headers=first_headers)).json()["id"]
    second = await client.post("/api/auth/login", json={"email": DEV2["email"], "password": DEV2["password"]})
    second_id = (await client.get("/api/auth/me", headers={
        "Authorization": "Bearer " + second.json()["access_token"],
    })).json()["id"]
    try:
        response = await client.post("/api/auth/logout", headers={
            **first_headers, "X-Request-ID": "audit-cookie-subject",
        })
        assert response.status_code == 200
        own = [event for event in events if event["request_id"] == "audit-cookie-subject"]
        access = next(event for event in own if event["action"] == "auth.access_revoke")
        refresh = next(event for event in own if event["action"] == "auth.refresh_revoke")
        assert access["actor"]["id"] == refresh["actor"]["id"] == first_id
        assert access["resource"]["id"] == first_id
        assert refresh["resource"]["id"] == second_id
    finally:
        client.cookies.clear()
