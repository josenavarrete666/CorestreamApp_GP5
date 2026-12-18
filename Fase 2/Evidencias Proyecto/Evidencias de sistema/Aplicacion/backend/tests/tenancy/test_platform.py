"""TRV-01.6: gestión de empresas, alta inicial y frontera de plataforma."""

import asyncio
import os
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.models import Invitation, UserDevice
from app.tenancy_schema import Client
from tests.tenancy.test_context_auth import PASSWORD, bearer, login
from tests.tenancy.test_context_auth import client as client
from tests.tenancy.test_context_auth import dataset as dataset
from tests.tenancy.test_context_auth import prepared as prepared
from tests.tenancy.test_context_auth import runtime as runtime

pytestmark = [pytest.mark.skipif(os.environ.get("TRV01_CONTEXT_TESTS") != "1",
                                reason="requiere ensayo multiempresa propio"),
              pytest.mark.asyncio(loop_scope="session")]
BASE = "/api/platform/clients"
ALLOWED = {"id", "code", "name", "status", "plan", "created_at", "updated_at", "onboarding_status"}


async def operator(client, dataset):
    return bearer(await login(client, dataset, "platform"))


async def new_company(client, headers, code=None, email=None):
    code = code or f"co-{uuid4().hex[:10]}"
    response = await client.post(f"{BASE}/", headers=headers, json={
        "name": f"Empresa {code}", "code": code, "admin_email": email or f"{code}@example.com", "plan": "PROFESSIONAL"})
    assert response.status_code == 201, response.text
    return response.json()


async def test_list_filters_and_exposes_only_administrative_fields(client, dataset):
    headers = await operator(client, dataset)
    listed = (await client.get(f"{BASE}/?limit=1", headers=headers)).json()
    assert listed["total"] == 2 and len(listed["items"]) == 1 and set(listed["items"][0]) == ALLOWED
    filtered = (await client.get(f"{BASE}/?code=company-b", headers=headers)).json()
    assert [row["code"] for row in filtered["items"]] == ["company-b"]
    assert filtered["items"][0]["onboarding_status"] == "ready"
    assert (await client.get(f"{BASE}/?limit=101", headers=headers)).status_code == 422
    assert (await client.get(f"{BASE}/?status=OTHER", headers=headers)).status_code == 422
    partial = await client.get(f"{BASE}/", params={"search": "PANY-B"}, headers=headers)
    assert partial.status_code == 200
    assert [row["code"] for row in partial.json()["items"]] == ["company-b"]
    literal = await client.get(f"{BASE}/", params={"search": "%"}, headers=headers)
    assert literal.json()["total"] == 0
    detail = await client.get(f"{BASE}/{dataset['a']['client_id']}", headers=headers)
    assert detail.status_code == 200 and set(detail.json()) == ALLOWED
    assert "a-admin@example.com" not in detail.text
    assert (await client.get(f"{BASE}/{uuid4()}", headers=headers)).status_code == 404


@pytest.mark.parametrize("role", ["ADMIN", "TEAM_LEADER", "DEVELOPER"])
async def test_business_identities_cannot_use_platform_api(client, dataset, role):
    headers = bearer(await login(client, dataset, role=role))
    assert (await client.get(f"{BASE}/", headers=headers)).status_code == 401
    assert (await client.post(f"{BASE}/{dataset['a']['client_id']}/suspend", headers=headers)).status_code == 401


@pytest.mark.parametrize("path", ["/api/users/", "/api/tickets/", "/api/applications/", "/api/documents/",
                                  "/api/devices/", "/api/notifications/", "/api/auth/me"])
async def test_platform_token_never_reaches_company_content(client, dataset, path):
    headers = await operator(client, dataset)
    assert (await client.get(path, headers=headers)).status_code == 401
    assert (await client.post("/api/auth/ws-ticket", headers=headers)).status_code == 401


async def test_anonymous_is_rejected(client, dataset):
    assert (await client.get(f"{BASE}/")).status_code == 401


async def test_create_invite_accept_creates_admin_only_in_new_company(client, dataset, runtime):
    headers = await operator(client, dataset)
    created = await new_company(client, headers, code="alta-inicial", email="primer-admin@example.com")
    company, invitation = created["client"], created["invitation"]
    assert company["status"] == "ACTIVE" and company["onboarding_status"] == "pending"
    assert invitation["email_sent"] is False and invitation["invite_path"].endswith(invitation["token"])
    table = Invitation.__table__
    with runtime[0].connect() as connection:
        row = connection.execute(sa.select(table).where(table.c.client_id == company["id"])).mappings().one()
    assert row["role"] == "ADMIN" and row["created_by_platform_id"] == dataset["platform"].account_id and row["created_by_id"] is None
    assert row["token_hash"] != invitation["token"]
    # El listado nunca vuelve a mostrar el secreto.
    assert invitation["token"] not in (await client.get(f"{BASE}/{company['id']}", headers=headers)).text
    accepted = await client.post(f"/api/invitations/{invitation['token']}/accept",
                                 json={"full_name": "Primer Admin", "password": PASSWORD})
    assert accepted.status_code == 201, accepted.text
    login_response = await client.post("/api/auth/login", json={"email": "primer-admin@example.com", "password": PASSWORD})
    assert login_response.status_code == 200 and login_response.json()["client_id"] == company["id"]
    client.cookies.clear()
    own = bearer({"access": login_response.json()["access_token"]})
    assert [u["email"] for u in (await client.get("/api/users/", headers=own)).json()] == ["primer-admin@example.com"]
    assert (await client.get(f"/api/users/{dataset['a']['users']['ADMIN']}", headers=own)).status_code == 404
    headers = await operator(client, dataset)
    assert (await client.get(f"{BASE}/{company['id']}", headers=headers)).json()["onboarding_status"] == "ready"
    # Con el alta completada no se reemite ni se reemplaza.
    assert (await client.post(f"{BASE}/{company['id']}/initial-admin-invitation", headers=headers)).status_code == 409


async def test_reissue_rotates_token_only_while_pending(client, dataset):
    headers = await operator(client, dataset)
    created = await new_company(client, headers)
    first = created["invitation"]["token"]
    response = await client.post(f"{BASE}/{created['client']['id']}/initial-admin-invitation", headers=headers)
    assert response.status_code == 200, response.text
    second = response.json()["invitation"]["token"]
    assert second != first
    assert (await client.get(f"/api/invitations/{first}")).status_code == 404
    assert (await client.get(f"/api/invitations/{second}")).status_code == 200


async def test_conflicts_do_not_reveal_or_move_existing_accounts(client, dataset, runtime):
    headers = await operator(client, dataset)
    for payload in ({"name": "X", "code": "nueva-x", "admin_email": dataset["b"]["emails"]["ADMIN"], "plan": "BASIC"},
                    {"name": "X", "code": "company-a", "admin_email": "libre@example.com", "plan": "BASIC"}):
        response = await client.post(f"{BASE}/", headers=headers, json=payload)
        assert response.status_code == 409, response.text
        assert str(dataset["b"]["client_id"]) not in response.text and "company-b" not in response.text
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(Client.__table__)) == 2


async def test_duplicate_code_race_creates_one_company_and_no_orphan_invitation(client, dataset, runtime):
    headers = await operator(client, dataset)
    body = lambda n: {"name": "Race", "code": "carrera-uno", "admin_email": f"race-{n}@example.com", "plan": "BASIC"}  # noqa: E731
    results = await asyncio.gather(*[client.post(f"{BASE}/", headers=headers, json=body(n)) for n in range(2)])
    assert sorted(r.status_code for r in results) == [201, 409], [r.text for r in results]
    table = Invitation.__table__
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(table).where(table.c.email.like("race-%"))) == 1


@pytest.mark.parametrize("body", [
    {"name": "X", "code": "A", "admin_email": "a@example.com", "plan": "BASIC"},
    {"name": " ", "code": "valido", "admin_email": "a@example.com", "plan": "BASIC"},
    {"name": "X", "code": "valido", "admin_email": "no-es-correo", "plan": "BASIC"},
    {"name": "X", "code": "valido", "admin_email": "a@example.com", "plan": "BASIC", "client_id": "1"},
    {"name": "X", "code": "valido", "admin_email": "a@example.com"},
    {"name": "X", "code": "valido", "admin_email": "a@example.com", "plan": "OTRO"},
])
async def test_create_validation(client, dataset, body):
    assert (await client.post(f"{BASE}/", headers=await operator(client, dataset), json=body)).status_code == 422


async def test_update_changes_only_name(client, dataset):
    headers = await operator(client, dataset)
    url = f"{BASE}/{dataset['a']['client_id']}"
    response = await client.patch(url, headers=headers, json={"name": "Nuevo nombre"})
    assert response.status_code == 200 and response.json()["name"] == "Nuevo nombre" and response.json()["code"] == "company-a"
    assert (await client.patch(url, headers=headers, json={"name": "X", "code": "otro"})).status_code == 422


async def version_of(runtime, client_id):
    table = Client.__table__
    with runtime[0].connect() as connection:
        return connection.scalar(sa.select(table.c.auth_version).where(table.c.id == client_id))


async def test_suspend_reactivate_cycle_only_affects_target(client, dataset, runtime):
    headers = await operator(client, dataset)
    cid = dataset["a"]["client_id"]
    tenant = await login(client, dataset)
    other = await login(client, dataset, "b")
    client.cookies.clear()
    response = await client.post(f"{BASE}/{cid}/suspend", headers=headers)
    assert response.status_code == 200 and response.json()["status"] == "SUSPENDED"
    assert await version_of(runtime, cid) == 2
    # Repetir no incrementa la versión.
    assert (await client.post(f"{BASE}/{cid}/suspend", headers=headers)).json()["status"] == "SUSPENDED"
    assert await version_of(runtime, cid) == 2
    blocked = await client.get("/api/tickets/", headers=bearer(tenant))
    assert blocked.status_code == 403 and blocked.json()["code"] == "CLIENT_SUSPENDED"
    assert (await client.get("/api/tickets/", headers=bearer(other))).status_code == 200
    failed = await client.post("/api/auth/login", json={"email": dataset["a"]["emails"]["DEVELOPER"], "password": PASSWORD})
    assert failed.status_code == 403 and failed.json()["code"] == "CLIENT_SUSPENDED"
    table = UserDevice.__table__
    with runtime[0].connect() as connection:
        states = dict(connection.execute(sa.select(table.c.client_id, table.c.is_active)).all())
    assert states[cid] is False and states[dataset["b"]["client_id"]] is True

    assert (await client.post(f"{BASE}/{cid}/reactivate", headers=headers)).json()["status"] == "ACTIVE"
    assert await version_of(runtime, cid) == 2
    # Los JWT anteriores a la suspensión no reviven y los dispositivos no se reactivan.
    assert (await client.get("/api/tickets/", headers=bearer(tenant))).status_code == 401
    with runtime[0].connect() as connection:
        assert dict(connection.execute(sa.select(table.c.client_id, table.c.is_active)).all())[cid] is False
    assert (await client.post("/api/auth/login", json={"email": dataset["a"]["emails"]["DEVELOPER"], "password": PASSWORD})).status_code == 200
    client.cookies.clear()


async def test_invitation_of_suspended_company_is_blocked(client, dataset):
    headers = await operator(client, dataset)
    created = await new_company(client, headers)
    await client.post(f"{BASE}/{created['client']['id']}/suspend", headers=headers)
    token = created["invitation"]["token"]
    response = await client.post(f"/api/invitations/{token}/accept", json={"full_name": "No", "password": PASSWORD})
    assert response.status_code == 403 and response.json()["code"] == "CLIENT_SUSPENDED"
    assert (await client.post(f"{BASE}/{created['client']['id']}/initial-admin-invitation", headers=headers)).status_code == 409


async def test_openapi_has_no_impersonation_or_delete(runtime):
    paths = runtime[1].openapi()["paths"]
    platform = {path: ops for path, ops in paths.items() if path.startswith("/api/platform/")}
    assert len(platform) == 10  # 4 auth + colección, detalle y 4 acciones de empresa.
    assert not any("delete" in ops for ops in platform.values())
    assert not any("impersonat" in path for path in platform)
