"""TRV-01.4: HTTP real ASGI + PostgreSQL/Redis propios; fixtures A/B marcados."""

import asyncio
import hashlib
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.database import get_engine
from app.models import Epic, Invitation, Notification, Ticket, User, UserDevice
from app.tenancy import (
    InvitationPrincipal,
    InvitationSession,
    TenantBoundaryError,
    business_session_maker,
)
from app.tenancy_schema import Client
from tests.tenancy.test_context_auth import PASSWORD, bearer, login
from tests.tenancy.test_context_auth import client as client
from tests.tenancy.test_context_auth import dataset as dataset
from tests.tenancy.test_context_auth import prepared as prepared
from tests.tenancy.test_context_auth import runtime as runtime

pytestmark = [pytest.mark.skipif(os.environ.get("TRV01_CONTEXT_TESTS") != "1",
                                reason="requiere ensayo HTTP candidato propio"),
              pytest.mark.asyncio(loop_scope="session")]


def ids(dataset):
    return {f"{label}_{name}": str(value) for label in ("a", "b")
            for name, value in dataset[label]["ids"].items()}


def payload(values, data):
    return {key: ([item.format(**values) for item in value] if isinstance(value, list)
                  else value.format(**values) if isinstance(value, str) else value)
            for key, value in data.items()}


@pytest.mark.parametrize("path", [
    "/api/applications/", "/api/applications/{a_applications}",
    "/api/epics/by-app/{a_applications}", "/api/epics/{a_epics}",
    "/api/tickets/", "/api/tickets/{a_tickets}", "/api/tickets/by-epic/{a_epics}",
    "/api/tickets/{a_tickets}/subtasks/", "/api/tickets/team-members", "/api/tickets/my-workbench",
    "/api/tickets/{a_tickets}/events",
    "/api/teams/", "/api/teams/{a_teams}", "/api/users/", "/api/users/count", "/api/users/{a_users}",
    "/api/incidents/", "/api/incidents/{a_incidents}", "/api/meetings/", "/api/meetings/{a_meetings}",
    "/api/invitations/pending", "/api/support-tickets/", "/api/analytics/support-summary",
    "/api/analytics/summary/{a_applications}", "/api/analytics/performance/{a_applications}",
    "/api/analytics/heatmap/{a_applications}", "/api/analytics/burndown/{a_epics}",
    "/api/analytics/export/csv/{a_applications}",
])
async def test_own_reads_aggregates_relationships_and_exports_exclude_b(client, dataset, path):
    tokens = await login(client, dataset, role="ADMIN")
    response = await client.get(path.format(**ids(dataset)), headers=bearer(tokens))
    assert response.status_code == 200, response.text
    for foreign_id in dataset["b"]["ids"].values():
        assert str(foreign_id) not in response.text
    assert "b-developer@example.com" not in response.text
    if path == "/api/users/count":
        assert response.json()["total"] == 3
    if path == "/api/analytics/summary/{a_applications}":
        assert response.json()["total_tickets"] == 1
    if path == "/api/tickets/":
        assert [row["id"] for row in response.json()] == [str(dataset["a"]["ids"]["tickets"])]


@pytest.mark.parametrize("method,path,data", [
    ("GET", "/api/applications/{b_applications}", {}),
    ("PUT", "/api/applications/{b_applications}", {"name": "No"}),
    ("DELETE", "/api/applications/{b_applications}", {}),
    ("GET", "/api/epics/{b_epics}", {}),
    ("PATCH", "/api/epics/{b_epics}/reorder", {"new_index": 0}),
    ("GET", "/api/tickets/{b_tickets}", {}),
    ("DELETE", "/api/tickets/{b_tickets}", {}),
    ("GET", "/api/tickets/{b_tickets}/subtasks/", {}),
    ("GET", "/api/teams/{b_teams}", {}),
    ("GET", "/api/users/{b_users}", {}),
    ("GET", "/api/incidents/{b_incidents}", {}),
    ("PATCH", "/api/incidents/{b_incidents}/status", {"status": "RESOLVED"}),
    ("GET", "/api/meetings/{b_meetings}", {}),
    ("POST", "/api/meetings/{b_meetings}/attendance", {"user_id": "{a_users}"}),
    ("POST", "/api/invitations/{b_invitations}/resend", {}),
    ("DELETE", "/api/notifications/{b_notifications}", {}),
    ("GET", "/api/analytics/summary/{b_applications}", {}),
    ("GET", "/api/analytics/performance/{b_applications}", {}),
    ("GET", "/api/analytics/heatmap/{b_applications}", {}),
    ("GET", "/api/analytics/burndown/{b_epics}", {}),
    ("GET", "/api/analytics/export/csv/{b_applications}", {}),
    ("GET", "/api/tickets/?assignee_id={b_users}", {}),
    ("GET", "/api/tickets/team-members?epic_id={b_epics}", {}),
    ("PUT", "/api/epics/{b_epics}", {"title": "No"}),
    ("DELETE", "/api/epics/{b_epics}", {}),
    ("PUT", "/api/teams/{b_teams}", {"name": "No"}),
    ("DELETE", "/api/teams/{b_teams}", {}),
    ("PUT", "/api/users/{b_users}", {"full_name": "No"}),
    ("DELETE", "/api/users/{b_users}", {}),
    ("POST", "/api/users/{b_users}/promote", {}),
    ("POST", "/api/users/{b_users}/demote", {}),
    ("POST", "/api/users/{b_users}/change-role", {"role": "ADMIN"}),
    ("POST", "/api/users/{b_users}/reset-password", {}),
    ("GET", "/api/users/{b_users}/stats", {}),
    ("PUT", "/api/tickets/{b_tickets}", {"title": "No"}),
    ("PATCH", "/api/tickets/{b_tickets}/reorder", {"new_index": 0}),
    ("POST", "/api/tickets/{b_tickets}/start", {}),
    ("POST", "/api/tickets/{b_tickets}/complete", {}),
    ("POST", "/api/tickets/{b_tickets}/question", {"question_text": "Consulta fuera de contexto"}),
    ("POST", "/api/tickets/{b_tickets}/resolve-question", {"resolution": "No"}),
    ("GET", "/api/tickets/{b_tickets}/events", {}),
    ("DELETE", "/api/tickets/{b_tickets}/subtasks/{b_subtasks}", {}),
    ("GET", "/api/support-tickets/{b_tickets}", {}),
    ("PUT", "/api/support-tickets/{b_tickets}", {"title": "No"}),
    ("POST", "/api/support-tickets/{b_tickets}/assign", {"assignee_id": "{a_users}"}),
    ("POST", "/api/support-tickets/{b_tickets}/investigate", {}),
    ("POST", "/api/support-tickets/{b_tickets}/resolve", {}),
    ("GET", "/api/support-tickets/{b_tickets}/events", {}),
    ("PATCH", "/api/meetings/{b_meetings}", {"title": "No"}),
    ("PATCH", "/api/incidents/{b_incidents}", {"title": "No"}),
])
@pytest.mark.parametrize("label", ["a", "b"])
async def test_foreign_and_nonexistent_resources_have_the_same_error(client, dataset, method, path, data, label):
    tokens = await login(client, dataset, label=label, role="ADMIN")
    values = ids(dataset)
    if label == "b":
        values = {key: str(dataset["b" if key.startswith("a_") else "a"]["ids"][key[2:]]) for key in values}
    rendered = path.format(**values)
    response = await client.request(method, rendered, json=payload(values, data), headers=bearer(tokens))
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "Recurso no encontrado"}
    missing = rendered
    for foreign_id in dataset["b" if label == "a" else "a"]["ids"].values():
        missing = missing.replace(str(foreign_id), str(uuid4()))
    response2 = await client.request(method, missing, json=payload(values, data), headers=bearer(tokens))
    assert response2.status_code == response.status_code and response2.json() == response.json()


@pytest.mark.parametrize("method,path,data", [
    ("POST", "/api/epics/", {"title": "No", "application_id": "{b_applications}"}),
    ("PUT", "/api/epics/{a_epics}", {"team_id": "{b_teams}"}),
    ("POST", "/api/tickets/", {"title": "No", "epic_id": "{a_epics}", "assignee_id": "{b_users}"}),
    ("PUT", "/api/tickets/{a_tickets}", {"assignee_id": "{b_users}"}),
    ("PATCH", "/api/tickets/{a_tickets}/move", {"new_epic_id": "{b_epics}"}),
    ("POST", "/api/tickets/{a_tickets}/redirect", {"to_user_id": "{b_users}", "justification": "Otra empresa"}),
    ("POST", "/api/teams/{a_teams}/members", {"userId": "{b_users}"}),
    ("DELETE", "/api/teams/{a_teams}/members/{b_team_members}", {}),
    ("PUT", "/api/tickets/{a_tickets}/subtasks/{b_subtasks}", {"title": "No"}),
    ("PATCH", "/api/tickets/{a_tickets}/subtasks/reorder", {"subtask_ids": ["{a_subtasks}", "{b_subtasks}"]}),
    ("POST", "/api/notifications/mark-read", {"notification_ids": ["{a_notifications}", "{b_notifications}"]}),
    ("POST", "/api/incidents/", {"title": "No", "application_id": "{b_applications}"}),
    ("PATCH", "/api/incidents/{a_incidents}", {"assigned_to_id": "{b_users}"}),
    ("POST", "/api/meetings/", {"title": "No", "scheduled_at": "2026-12-01T12:00:00Z", "application_id": "{b_applications}"}),
    ("POST", "/api/meetings/{a_meetings}/attendance", {"user_id": "{b_users}"}),
    ("POST", "/api/support-tickets/", {"title": "No", "linked_ticket_id": "{b_tickets}"}),
])
async def test_foreign_references_fail_before_mutation(client, dataset, runtime, method, path, data):
    tokens = await login(client, dataset, role="ADMIN")
    values = ids(dataset)
    response = await client.request(method, path.format(**values), json=payload(values, data), headers=bearer(tokens))
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "Recurso no encontrado"}
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(Ticket.__table__.c.assignee_id).where(
            Ticket.__table__.c.id == dataset["a"]["ids"]["tickets"])) == dataset["a"]["ids"]["users"]
        assert connection.scalar(sa.select(Notification.__table__.c.is_read).where(
            Notification.__table__.c.id == dataset["a"]["ids"]["notifications"])) is False


@pytest.mark.parametrize("path,data", [
    ("/api/applications/", {"name": "No"}), ("/api/epics/", {"title": "No", "application_id": "{a_applications}"}),
    ("/api/tickets/", {"title": "No", "epic_id": "{a_epics}"}),
    ("/api/teams/", {"name": "No"}), ("/api/incidents/", {"title": "No"}),
    ("/api/meetings/", {"title": "No", "scheduled_at": "2026-12-01T12:00:00Z"}),
    ("/api/invitations/", {"email": "new@example.com", "role": "DEVELOPER"}),
])
async def test_body_cannot_assign_company(client, dataset, path, data):
    tokens = await login(client, dataset, role="ADMIN")
    body = payload(ids(dataset), data) | {"client_id": str(dataset["b"]["client_id"])}
    response = await client.post(path, json=body, headers=bearer(tokens))
    assert response.status_code == 422, response.text


async def test_pagination_counts_and_selectors_do_not_change_context(client, dataset):
    tokens = await login(client, dataset, role="ADMIN")
    headers = bearer(tokens) | {"X-Client-Id": str(dataset["b"]["client_id"])}
    query = f"?client_id={dataset['b']['client_id']}&skip=1&limit=1"
    response = await client.get(f"/api/users/{query}", headers=headers)
    assert response.status_code == 200 and len(response.json()) == 1, response.text
    assert response.json()[0]["id"] in {str(value) for value in dataset["a"]["users"].values()}
    assert (await client.get("/api/users/count", headers=headers)).json()["total"] == 3


async def test_notifications_are_personal_and_bulk_cannot_touch_b(client, dataset):
    tokens = await login(client, dataset)
    headers = bearer(tokens)
    response = await client.get("/api/notifications/", headers=headers)
    assert [row["id"] for row in response.json()] == [str(dataset["a"]["ids"]["notifications"])]
    assert (await client.get("/api/notifications/unread-count", headers=headers)).json()["unread_count"] == 1
    response = await client.post("/api/notifications/mark-all-read", headers=headers)
    assert response.status_code == 200, response.text
    assert (await client.get("/api/notifications/unread-count", headers=headers)).json()["unread_count"] == 0
    response = await client.delete("/api/notifications/read", headers=headers)
    assert response.status_code == 204, response.text
    other = await login(client, dataset, label="b")
    assert (await client.get("/api/notifications/unread-count", headers=bearer(other))).json()["unread_count"] == 1


async def test_own_crud_reorder_and_delete_do_not_touch_b(client, dataset, runtime):
    headers = bearer(await login(client, dataset, role="ADMIN"))
    a = ids(dataset)
    response = await client.post("/api/epics/", json={"title": "Second", "application_id": a["a_applications"]}, headers=headers)
    assert response.status_code == 201, response.text
    eid = response.json()["id"]
    response = await client.patch(f"/api/epics/{eid}/reorder", json={"new_index": 0}, headers=headers)
    assert response.status_code == 200 and response.json()["order_index"] == 0, response.text
    response = await client.post("/api/tickets/", json={"title": "New A", "epic_id": eid, "assignee_id": a["a_users"]}, headers=headers)
    assert response.status_code == 201, response.text
    tid = response.json()["id"]
    response = await client.patch(f"/api/tickets/{tid}/reorder", json={"new_index": 0}, headers=headers)
    assert response.status_code == 200, response.text
    response = await client.patch(f"/api/tickets/{tid}/move", json={"new_epic_id": a["a_epics"]}, headers=headers)
    assert response.status_code == 200, response.text
    response = await client.put(f"/api/tickets/{tid}", json={"title": "Changed A"}, headers=headers)
    assert response.status_code == 200 and response.json()["title"] == "Changed A", response.text
    response = await client.delete(f"/api/tickets/{tid}", headers=headers)
    assert response.status_code == 204, response.text
    response = await client.delete(f"/api/epics/{eid}", headers=headers)
    assert response.status_code == 204, response.text
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(Epic.__table__.c.order_index).where(Epic.__table__.c.id == dataset["b"]["ids"]["epics"])) == 0
        assert connection.scalar(sa.select(Ticket.__table__.c.title).where(Ticket.__table__.c.id == dataset["b"]["ids"]["tickets"])) == "Ticket b"


async def test_reorder_uses_list_positions_after_deleting_middle_epic(client, dataset):
    headers = bearer(await login(client, dataset, role="ADMIN"))
    app_id = ids(dataset)["a_applications"]
    created = []
    for title in ("Middle", "Last"):
        response = await client.post("/api/epics/", json={
            "title": title, "application_id": app_id,
        }, headers=headers)
        assert response.status_code == 201, response.text
        created.append(response.json()["id"])

    assert (await client.delete(f"/api/epics/{created[0]}", headers=headers)).status_code == 204
    first = ids(dataset)["a_epics"]
    moved = await client.patch(f"/api/epics/{first}/reorder", json={"new_index": 1}, headers=headers)
    assert moved.status_code == 200, moved.text
    listing = await client.get(f"/api/epics/by-app/{app_id}", headers=headers)
    assert [(epic["id"], epic["order_index"]) for epic in listing.json()] == [(created[1], 0), (first, 1)]


async def test_rbac_and_status_transitions_use_only_company_effects(client, dataset, monkeypatch):
    from app.routers import tickets
    from app.services import notification_service, timer_service

    prefix = f"corestream:test:client:{dataset['a']['client_id']}:"
    used, pushes = [], []

    async def publish(channel, data):
        used.append(channel)
        return 0

    async def cache(key, *args, **kwargs):
        used.append(key)
        return True
    monkeypatch.setattr(tickets, "publish_message", publish)
    monkeypatch.setattr(notification_service, "publish_message", publish)
    monkeypatch.setattr(notification_service, "schedule_push", lambda ids, client=None: pushes.append(client))
    monkeypatch.setattr(timer_service, "set_cached_value", cache)
    monkeypatch.setattr(timer_service, "delete_cached_value", cache)
    tid = dataset["a"]["ids"]["tickets"]
    admin = bearer(await login(client, dataset, role="ADMIN"))
    response = await client.post(f"/api/tickets/{tid}/start", headers=admin)
    assert response.status_code == 403, response.text
    dev = bearer(await login(client, dataset))
    response = await client.post("/api/epics/", json={"title": "No", "application_id": str(dataset["a"]["ids"]["applications"])}, headers=dev)
    assert response.status_code == 403, response.text
    response = await client.post(f"/api/tickets/{tid}/start", headers=dev)
    assert response.status_code == 200 and response.json()["status"] == "IN_PROGRESS", response.text
    response = await client.post(f"/api/tickets/{tid}/question", json={"question_text": "Necesito una decisión"}, headers=dev)
    assert response.status_code == 200 and response.json()["status"] == "BLOCKED_QUESTION", response.text
    response = await client.post(f"/api/tickets/{tid}/resolve-question", json={"resolution": "Continuar"}, headers=dev)
    assert response.status_code == 403, response.text
    response = await client.post(f"/api/tickets/{tid}/resolve-question", json={"resolution": "Continuar"}, headers=admin)
    assert response.status_code == 200 and response.json()["status"] == "IN_PROGRESS", response.text
    response = await client.post(f"/api/tickets/{tid}/complete", json={}, headers=dev)
    assert response.status_code == 200 and response.json()["status"] == "COMPLETED", response.text
    assert used and all(key.startswith(prefix) for key in used), used
    assert pushes and all(item.id == dataset["a"]["client_id"] for item in pushes)


async def test_global_email_conflicts_and_errors_do_not_leak_foreign_details(client, dataset):
    headers = bearer(await login(client, dataset, role="ADMIN"))
    response = await client.post("/api/invitations/", json={"email": dataset["b"]["emails"]["ADMIN"], "role": "DEVELOPER"}, headers=headers)
    assert response.status_code == 409, response.text
    assert "company-b" not in response.text and str(dataset["b"]["client_id"]) not in response.text
    dev = bearer(await login(client, dataset))
    response = await client.post("/api/invitations/", json={"email": dataset["b"]["emails"]["ADMIN"], "role": "DEVELOPER"}, headers=dev)
    assert response.status_code == 403, response.text
    response = await client.post("/api/users/", json={"email": dataset["b"]["emails"]["ADMIN"], "password": "SyntheticCreated123!", "full_name": "No"}, headers=dev)
    assert response.status_code == 403, response.text


async def test_platform_identity_cannot_read_business_and_suspension_is_rechecked(client, dataset, runtime):
    platform = await login(client, dataset, label="platform")
    assert (await client.get("/api/applications/", headers=bearer(platform))).status_code == 401
    tokens = await login(client, dataset, role="ADMIN")
    with runtime[0].begin() as connection:
        connection.execute(Client.__table__.update().where(Client.id == dataset["a"]["client_id"]).values(status="SUSPENDED", auth_version=2))
    response = await client.get("/api/applications/", headers=bearer(tokens))
    assert response.status_code == 403 and response.json()["code"] == "CLIENT_SUSPENDED"


async def test_public_invitation_is_scoped_single_use_and_not_a_business_session(client, dataset, runtime, monkeypatch):
    # Dos conexiones simultáneas: sin FOR UPDATE el consumo se convierte en carrera
    # de unicidad (409), no en un único ganador y un enlace ya consumido (410).
    monkeypatch.setattr(get_engine().pool, "_max_overflow", 1)
    raw = f"synthetic-invitation-{uuid4().hex}"
    invitation_id = dataset["a"]["ids"]["invitations"]
    with runtime[0].begin() as connection:
        connection.execute(Invitation.__table__.update().where(Invitation.id == invitation_id).values(
            token_hash=hashlib.sha256(raw.encode()).hexdigest(), expires_at=datetime.now(timezone.utc) + timedelta(hours=1)))
    response = await client.get(f"/api/invitations/{raw}")
    assert response.status_code == 200 and response.json()["email"] == "invite-a@example.com", response.text
    data = {"full_name": "Invited admin", "password": "SyntheticInvitation123!"}
    responses = await asyncio.gather(*[client.post(f"/api/invitations/{raw}/accept", json=data) for _ in range(2)])
    assert sorted(response.status_code for response in responses) == [201, 410], [r.text for r in responses]
    with runtime[0].connect() as connection:
        rows = connection.execute(sa.select(User.__table__.c.client_id).where(User.email == "invite-a@example.com")).all()
        assert rows == [(dataset["a"]["client_id"],)]
        role_id = connection.scalar(sa.select(User.__table__.c.role_id).where(User.email == "invite-a@example.com"))
    principal = InvitationPrincipal(invitation_id, dataset["a"]["principal"].client, "invite-a@example.com", role_id)
    factory = async_sessionmaker(get_engine(), sync_session_class=InvitationSession)
    async with factory(principal=principal) as db:
        with pytest.raises(TenantBoundaryError):
            await db.scalars(sa.select(Ticket))
        with pytest.raises(TenantBoundaryError):
            await db.execute(sa.update(Invitation).values(used_at=None))
        with pytest.raises(TenantBoundaryError):
            db.add(User(email="other@example.com", role_id=role_id, is_active=True))
        invitation = await db.get(Invitation, invitation_id)
        assert await db.get(Invitation, dataset["b"]["ids"]["invitations"]) is None
        await db.delete(invitation)
        with pytest.raises(TenantBoundaryError):
            await db.flush()
        await db.rollback()


async def test_own_users_teams_meetings_and_incidents_mutations(client, dataset):
    headers = bearer(await login(client, dataset, role="ADMIN"))
    response = await client.post("/api/users/", headers=headers, json={
        "email": "Created-A@Example.com", "password": "SyntheticCreated123!", "full_name": "Created A"})
    assert response.status_code == 201, response.text
    assert response.json()["email"] == "created-a@example.com"
    uid = response.json()["id"]
    for action, body, role in (("promote", None, "TEAM_LEADER"), ("demote", None, "DEVELOPER"),
                               ("change-role", {"role": "TEAM_LEADER"}, "TEAM_LEADER")):
        response = await client.post(f"/api/users/{uid}/{action}", headers=headers, json=body)
        assert response.status_code == 200 and response.json()["role"] == role, response.text
    response = await client.get(f"/api/users/{uid}/stats", headers=headers)
    assert response.status_code == 200, response.text
    response = await client.put(f"/api/users/{uid}", headers=headers, json={"full_name": "Updated A"})
    assert response.status_code == 200 and response.json()["full_name"] == "Updated A", response.text
    response = await client.post("/api/teams/", headers=headers, json={"name": "Team A created"})
    assert response.status_code == 201, response.text
    team_id = response.json()["id"]
    response = await client.post(f"/api/teams/{team_id}/members", headers=headers, json={"userId": uid})
    assert response.status_code == 201, response.text
    response = await client.delete(f"/api/teams/{team_id}/members/{response.json()['id']}", headers=headers)
    assert response.status_code == 204, response.text
    response = await client.post("/api/meetings/", headers=headers, json={
        "title": "Meeting A created", "scheduled_at": "2026-12-01T12:00:00Z",
        "application_id": str(dataset["a"]["ids"]["applications"])})
    assert response.status_code == 201, response.text
    meeting_id = response.json()["id"]
    response = await client.post(f"/api/meetings/{meeting_id}/attendance", headers=headers, json={"user_id": uid})
    assert response.status_code == 201 and response.json()["user_id"] == uid, response.text
    response = await client.patch(f"/api/meetings/{meeting_id}", headers=headers, json={"title": "Meeting A updated"})
    assert response.status_code == 200, response.text
    response = await client.post("/api/incidents/", headers=headers, json={"title": "Incident A created", "assigned_to_id": uid})
    assert response.status_code == 201, response.text
    incident_id = response.json()["id"]
    response = await client.patch(f"/api/incidents/{incident_id}/status", headers=headers, json={"status": "MITIGATED"})
    assert response.status_code == 200 and response.json()["status"] == "MITIGATED", response.text
    other = bearer(await login(client, dataset, label="b", role="ADMIN"))
    for path in (f"/api/users/{uid}", f"/api/teams/{team_id}", f"/api/meetings/{meeting_id}", f"/api/incidents/{incident_id}"):
        assert (await client.get(path, headers=other)).status_code == 404


async def test_own_support_subtasks_and_redirection_preserve_scoped_events(client, dataset, monkeypatch):
    from app.services.ticket_redirection import manager

    async def scoped(*args, client_id=None, **kwargs):
        if client_id != dataset["a"]["client_id"]:
            pytest.fail("La redirección debe publicar con la empresa de la sesión")
    monkeypatch.setattr(manager, "publish_ticket_event", scoped)
    dev = bearer(await login(client, dataset))
    tid = dataset["a"]["ids"]["tickets"]
    response = await client.post(f"/api/tickets/{tid}/subtasks/", headers=dev, json={"title": "New subtask A"})
    assert response.status_code == 201, response.text
    sid = response.json()["id"]
    response = await client.patch(f"/api/tickets/{tid}/subtasks/reorder", headers=dev, json={"subtask_ids": [sid, str(dataset["a"]["ids"]["subtasks"])]})
    assert response.status_code == 200 and response.json()[0]["id"] == sid, response.text
    response = await client.put(f"/api/tickets/{tid}/subtasks/{sid}", headers=dev, json={"is_completed": True})
    assert response.status_code == 200, response.text
    response = await client.delete(f"/api/tickets/{tid}/subtasks/{sid}", headers=dev)
    assert response.status_code == 204, response.text
    response = await client.post("/api/support-tickets/", headers=dev, json={"title": "Support A", "linked_ticket_id": str(tid)})
    assert response.status_code == 201, response.text
    support_id = response.json()["id"]
    leader = bearer(await login(client, dataset, role="TEAM_LEADER"))
    response = await client.post(f"/api/support-tickets/{support_id}/assign", headers=leader, json={"assignee_id": str(dataset["a"]["users"]["DEVELOPER"])})
    assert response.status_code == 200, response.text
    for action, body in (("investigate", None), ("resolve", {})):
        response = await client.post(f"/api/support-tickets/{support_id}/{action}", headers=dev, json=body)
        assert response.status_code == 200, response.text
    response = await client.get(f"/api/support-tickets/{support_id}/events", headers=dev)
    assert response.status_code == 200 and response.json(), response.text
    response = await client.post(f"/api/tickets/{tid}/redirect", headers=dev, json={
        "to_user_id": str(dataset["a"]["users"]["TEAM_LEADER"]), "justification": "Transferir dentro de A"})
    assert response.status_code == 200, response.text
    other = bearer(await login(client, dataset, label="b"))
    assert (await client.get(f"/api/support-tickets/{support_id}", headers=other)).status_code == 404


@pytest.mark.parametrize("state,expected", [("expired", 410), ("used", 410), ("suspended", 403)])
async def test_public_invitation_rejects_expired_used_and_suspended_company(client, dataset, runtime, state, expected):
    raw = f"synthetic-invitation-{uuid4().hex}"
    values = {"token_hash": hashlib.sha256(raw.encode()).hexdigest()}
    if state == "expired":
        values["expires_at"] = datetime.now(timezone.utc) - timedelta(hours=1)
    if state == "used":
        values["used_at"] = datetime.now(timezone.utc)
    with runtime[0].begin() as connection:
        connection.execute(Invitation.__table__.update().where(Invitation.id == dataset["a"]["ids"]["invitations"]).values(**values))
        if state == "suspended":
            connection.execute(Client.__table__.update().where(Client.id == dataset["a"]["client_id"]).values(status="SUSPENDED"))
    response = await client.post(f"/api/invitations/{raw}/accept", json={"full_name": "No", "password": "SyntheticInvitation123!"})
    assert response.status_code == expected, response.text


async def test_subtask_body_cannot_replace_the_path_ticket(client, dataset):
    headers = bearer(await login(client, dataset))
    response = await client.post(f"/api/tickets/{dataset['a']['ids']['tickets']}/subtasks/", headers=headers,
                                 json={"title": "No", "ticket_id": str(dataset["b"]["ids"]["tickets"])})
    assert response.status_code == 422, response.text


async def test_invitation_create_and_rotation_keep_role_and_company_bound(client, dataset):
    leader = bearer(await login(client, dataset, role="TEAM_LEADER"))
    body = {"email": "new-invited@example.com", "role": "DEVELOPER"}
    assert (await client.post("/api/invitations/", headers=leader, json=body)).status_code == 403
    assert (await client.get("/api/invitations/pending", headers=leader)).status_code == 403
    admin = bearer(await login(client, dataset, role="ADMIN"))
    response = await client.post("/api/invitations/", headers=admin, json=body)
    assert response.status_code == 201, response.text
    original = response.json()
    other = bearer(await login(client, dataset, label="b", role="ADMIN"))
    assert (await client.post(f"/api/invitations/{original['id']}/resend", headers=other)).status_code == 404
    pending_b = await client.get("/api/invitations/pending", headers=other)
    assert original["id"] not in {item["id"] for item in pending_b.json()}
    assert (await client.post(f"/api/invitations/{original['id']}/resend", headers=leader)).status_code == 403
    response = await client.post(f"/api/invitations/{original['id']}/resend", headers=admin)
    assert response.status_code == 200 and response.json()["role"] == "DEVELOPER", response.text
    rotated = response.json()["token"]
    assert rotated != original["token"]
    assert (await client.get(f"/api/invitations/{original['token']}")).status_code == 404
    assert (await client.get(f"/api/invitations/{rotated}")).status_code == 200


async def test_cancel_invitation_invalidates_link_and_allows_another_role(client, dataset, monkeypatch):
    monkeypatch.setattr("app.routers.invitations.send_invitation_email", AsyncMock(return_value=False))
    admin = bearer(await login(client, dataset, role="ADMIN"))
    leader = bearer(await login(client, dataset, role="TEAM_LEADER"))
    other_admin = bearer(await login(client, dataset, label="b", role="ADMIN"))
    invite = {"email": "cancel-invite@example.com", "role": "DEVELOPER"}
    original = await client.post("/api/invitations/", headers=admin, json=invite)
    assert original.status_code == 201, original.text
    invitation = original.json()
    admin_path = f"/api/invitations/{invitation['id']}"
    public_path = f"/api/invitations/{invitation['token']}"
    signup = {"full_name": "Reinvited member", "password": "SyntheticReinvited456!"}

    assert (await client.delete(admin_path, headers=leader)).status_code == 403
    assert (await client.delete(admin_path, headers=other_admin)).status_code == 404
    assert (await client.delete(admin_path, headers=admin)).status_code == 204
    assert (await client.delete(admin_path, headers=admin)).status_code == 204
    assert (await client.get(public_path)).status_code == 404
    assert (await client.post(f"{public_path}/accept", json=signup)).status_code == 404
    assert (await client.post(f"{admin_path}/resend", headers=admin)).status_code == 410
    pending = await client.get("/api/invitations/pending", headers=admin)
    assert invitation["id"] not in {row["id"] for row in pending.json()}

    replacement = await client.post("/api/invitations/", headers=admin, json={**invite, "role": "TEAM_LEADER"})
    assert replacement.status_code == 201, replacement.text
    new_invite = replacement.json()
    assert new_invite["role"] == "TEAM_LEADER"
    accepted = await client.post(f"/api/invitations/{new_invite['token']}/accept", json=signup)
    assert accepted.status_code == 201, accepted.text
    assert (await client.delete(f"/api/invitations/{new_invite['id']}", headers=admin)).status_code == 410


async def test_remove_account_preserves_history_and_allows_a_fresh_invitation(client, dataset, monkeypatch):
    monkeypatch.setattr("app.routers.invitations.send_invitation_email", AsyncMock(return_value=False))
    company = dataset["a"]
    user_id = company["ids"]["users"]
    email = company["emails"]["DEVELOPER"]
    url = f"/api/users/{user_id}?release_email=true"
    admin = bearer(await login(client, dataset, role="ADMIN"))
    other_admin = bearer(await login(client, dataset, label="b", role="ADMIN"))
    original_session = bearer(await login(client, dataset))

    assert (await client.delete(url, headers=original_session)).status_code == 403
    assert (await client.delete(url, headers=other_admin)).status_code == 404
    admin_id = (await client.get("/api/auth/me", headers=admin)).json()["id"]
    assert (await client.delete(f"/api/users/{admin_id}?release_email=true", headers=admin)).status_code == 400

    response = await client.delete(url, headers=admin)
    assert response.status_code == 204, response.text
    assert (await client.get("/api/auth/me", headers=original_session)).status_code == 401
    async with business_session_maker()(principal=company["principal"]) as db:
        user = await db.get(User, user_id)
        assert user is not None and not user.is_active and user.email != email
        ticket = await db.get(Ticket, company["ids"]["tickets"])
        assert ticket is not None and ticket.assignee_id == user_id
        assert not (await db.scalars(sa.select(UserDevice.id).where(
            UserDevice.user_id == user_id, UserDevice.is_active,
        ))).first()

    response = await client.post("/api/invitations/", headers=admin, json={"email": email, "role": "DEVELOPER"})
    assert response.status_code == 201, response.text
    invitation = response.json()
    # Repetir la baja de la cuenta anterior conserva la invitación nueva.
    assert (await client.delete(url, headers=admin)).status_code == 204
    new_password = "SyntheticReinvited456!"
    response = await client.post(f"/api/invitations/{invitation['token']}/accept", json={
        "full_name": "Reinvited developer", "password": new_password,
    })
    assert response.status_code == 201, response.text
    old_login = await client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert old_login.status_code == 401
    new_login = await client.post("/api/auth/login", json={"email": email, "password": new_password})
    assert new_login.status_code == 200, new_login.text
    new_profile = await client.get("/api/auth/me", headers=bearer({"access": new_login.json()["access_token"]}))
    assert new_profile.status_code == 200, new_profile.text
    assert new_profile.json()["id"] != str(user_id)


async def test_http_pool_reuse_after_failed_write_keeps_other_company(client, dataset):
    headers = bearer(await login(client, dataset, role="ADMIN"))
    response = await client.patch(f"/api/epics/{dataset['a']['ids']['epics']}/reorder", headers=headers, json={"new_index": -1})
    assert response.status_code == 400, response.text
    other = bearer(await login(client, dataset, label="b", role="ADMIN"))
    response = await client.get("/api/applications/", headers=other)
    assert response.status_code == 200 and [row["id"] for row in response.json()] == [str(dataset["b"]["ids"]["applications"])]
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        assert await db.get(Ticket, UUID(str(dataset["b"]["ids"]["tickets"]))) is None
