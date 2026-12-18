"""TRV-02: el plan de cada empresa decide qué rutas responde el servidor."""

import ast
import asyncio
import inspect
import json
import os
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app import plans, tenancy_candidate
from app.models import Incident
from app.tenancy_schema import Client
from tests.tenancy.test_context_auth import bearer, login
from tests.tenancy.test_context_auth import client as client
from tests.tenancy.test_context_auth import dataset as dataset
from tests.tenancy.test_context_auth import prepared as prepared
from tests.tenancy.test_context_auth import runtime as runtime

pytestmark = [pytest.mark.skipif(os.environ.get("TRV01_CONTEXT_TESTS") != "1",
                                reason="requiere ensayo multiempresa propio"),
              pytest.mark.asyncio(loop_scope="session")]

GATED_READS = [
    ("incidents", "/api/incidents/"),
    ("support", "/api/support-tickets/"),
    ("meetings", "/api/meetings/"),
    ("documents", "/api/documents/"),
    ("analytics", "/api/analytics/support-summary"),
]
BASE_READS = ["/api/applications/", "/api/tickets/", "/api/teams/", "/api/users/", "/api/notifications/", "/api/devices/"]
UNGATED_ROUTERS = {"tenant_auth", "platform_auth", "platform_clients", "tenant_websocket"}


def set_plan_sql(runtime, dataset, label, plan):
    table = Client.__table__
    with runtime[0].begin() as connection:
        connection.execute(sa.update(table).where(table.c.id == dataset[label]["client_id"]).values(plan=plan))


def assert_denied(response, feature):
    assert response.status_code == 402, response.text
    assert response.json() == {"detail": "Esta función no está incluida en el plan de tu empresa",
                               "code": "FEATURE_NOT_IN_PLAN", "feature": feature}


def test_catalog_only_defines_known_plans_and_fails_closed():
    assert set(plans.PLAN_FEATURES) == {plans.BASIC, plans.PROFESSIONAL}
    assert plans.PLAN_FEATURES[plans.BASIC] < plans.PLAN_FEATURES[plans.PROFESSIONAL]
    assert plans.plan_features(None) == frozenset() and plans.plan_features("OTRO") == frozenset()


async def test_every_business_router_has_exactly_one_feature_flag():
    # Estático a propósito: FastAPI no expone públicamente las dependencias de un router incluido.
    tree = ast.parse(inspect.getsource(tenancy_candidate))
    flagged = {}
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "include_router"):
            continue
        router = call.args[0].value.id
        dependencies = next((k.value for k in call.keywords if k.arg == "dependencies"), None)
        if router in UNGATED_ROUTERS:
            assert dependencies is None or "require_feature" not in ast.unparse(dependencies), router
            continue
        assert dependencies is not None, router
        flags = [n for n in ast.walk(dependencies) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "require_feature"]
        assert len(flags) == 1, router
        assert getattr(plans, flags[0].args[0].attr) in plans.PLAN_FEATURES[plans.PROFESSIONAL], router
        # La bandera se evalúa antes de resolver referencias: un plan no revela existencia ajena.
        assert ast.unparse(dependencies).index("require_feature") < ast.unparse(dependencies).index("validate_references"), router
        flagged[router] = flags[0].args[0].attr
    assert len(flagged) == 16


@pytest.mark.parametrize("feature,path", GATED_READS)
async def test_professional_allows_and_basic_denies(client, dataset, runtime, feature, path):
    headers = bearer(await login(client, dataset, role="ADMIN"))
    assert (await client.get(path, headers=headers)).status_code == 200
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    assert_denied(await client.get(path, headers=headers), feature)


@pytest.mark.parametrize("path", BASE_READS)
async def test_basic_keeps_daily_work(client, dataset, runtime, path):
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    response = await client.get(path, headers=bearer(await login(client, dataset, role="ADMIN")))
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("own,other", [("a", "b"), ("b", "a")])
async def test_plan_of_one_company_does_not_affect_other(client, dataset, runtime, own, other):
    set_plan_sql(runtime, dataset, own, plans.BASIC)
    assert_denied(await client.get("/api/incidents/", headers=bearer(await login(client, dataset, own, "ADMIN"))), "incidents")
    assert (await client.get("/api/incidents/", headers=bearer(await login(client, dataset, other, "ADMIN")))).status_code == 200


async def test_denied_mutation_has_no_effect_and_does_not_reveal_references(client, dataset, runtime):
    table = Incident.__table__
    with runtime[0].connect() as connection:
        before = connection.scalar(sa.select(sa.func.count()).select_from(table))
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    headers = bearer(await login(client, dataset, role="ADMIN"))
    assert_denied(await client.post("/api/incidents/", headers=headers, json={"title": "No debe crearse"}), "incidents")
    assert_denied(await client.get(f"/api/incidents/{dataset['b']['ids']['incidents']}", headers=headers), "incidents")
    assert_denied(await client.get(f"/api/incidents/{uuid4()}", headers=headers), "incidents")
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(table)) == before


async def test_authentication_and_role_errors_keep_their_own_code(client, dataset, runtime):
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    assert (await client.get("/api/incidents/")).status_code == 401
    developer = bearer(await login(client, dataset))
    assert (await client.post("/api/applications/", headers=developer, json={"name": "No"})).status_code == 403
    table = Client.__table__
    with runtime[0].begin() as connection:
        connection.execute(sa.update(table).where(table.c.id == dataset["a"]["client_id"]).values(status="SUSPENDED"))
    suspended = await client.get("/api/incidents/", headers=developer)
    assert suspended.status_code == 403 and suspended.json()["code"] == "CLIENT_SUSPENDED"


async def test_missing_plan_in_context_fails_closed():
    from app.middleware.tenant_http import FeatureNotInPlan, require_feature
    from app.tenancy import BusinessPrincipal, ClientContext

    principal = BusinessPrincipal(uuid4(), ClientContext(uuid4(), 1, "sin-plan", "Sin plan"), "ADMIN")
    with pytest.raises(FeatureNotInPlan):
        await require_feature(plans.PROJECTS)(principal)


async def test_profile_exposes_effective_plan(client, dataset, runtime):
    headers = bearer(await login(client, dataset))
    profile = (await client.get("/api/auth/me", headers=headers)).json()
    assert profile["plan"] == {"code": "PROFESSIONAL", "features": sorted(plans.PLAN_FEATURES[plans.PROFESSIONAL]), "audit_retention_days": 365}
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    profile = (await client.get("/api/auth/me", headers=headers)).json()
    assert profile["plan"] == {"code": "BASIC", "features": sorted(plans.PLAN_FEATURES[plans.BASIC]), "audit_retention_days": 30}


async def test_platform_changes_plan_without_closing_sessions_and_is_idempotent(client, dataset, runtime):
    operator = bearer(await login(client, dataset, "platform"))
    tenant = bearer(await login(client, dataset))
    url = f"/api/platform/clients/{dataset['a']['client_id']}/plan"
    response = await client.post(url, headers=operator, json={"plan": "BASIC"})
    assert response.status_code == 200 and response.json()["plan"] == "BASIC"
    assert (await client.post(url, headers=operator, json={"plan": "BASIC"})).status_code == 200
    assert_denied(await client.get("/api/incidents/", headers=tenant), "incidents")
    assert (await client.post(url, headers=operator, json={"plan": "PROFESSIONAL"})).json()["plan"] == "PROFESSIONAL"
    assert (await client.get("/api/incidents/", headers=tenant)).status_code == 200
    table = Client.__table__
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(table.c.auth_version).where(table.c.id == dataset["a"]["client_id"])) == 1


@pytest.mark.parametrize("body", [{"plan": "ENTERPRISE"}, {}, {"plan": "BASIC", "client_id": "1"}])
async def test_plan_change_validation(client, dataset, body):
    operator = bearer(await login(client, dataset, "platform"))
    response = await client.post(f"/api/platform/clients/{dataset['a']['client_id']}/plan", headers=operator, json=body)
    assert response.status_code == 422


@pytest.mark.parametrize("role", ["ADMIN", "TEAM_LEADER", "DEVELOPER"])
async def test_company_identities_cannot_change_their_plan(client, dataset, role):
    headers = bearer(await login(client, dataset, role=role))
    response = await client.post(f"/api/platform/clients/{dataset['a']['client_id']}/plan", headers=headers, json={"plan": "PROFESSIONAL"})
    assert response.status_code == 401


async def test_create_company_with_basic_plan_applies_it(client, dataset):
    operator = bearer(await login(client, dataset, "platform"))
    code = f"plan-{uuid4().hex[:8]}"
    created = await client.post("/api/platform/clients/", headers=operator, json={
        "name": "Empresa básica", "code": code, "admin_email": f"{code}@example.com", "plan": "BASIC"})
    assert created.status_code == 201 and created.json()["client"]["plan"] == "BASIC"
    password = "SyntheticBasicPlan123!"
    token = created.json()["invitation"]["token"]
    assert (await client.post(f"/api/invitations/{token}/accept", json={"full_name": "Admin", "password": password})).status_code == 201
    response = await client.post("/api/auth/login", json={"email": f"{code}@example.com", "password": password})
    client.cookies.clear()
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert_denied(await client.get("/api/incidents/", headers=headers), "incidents")


async def test_storage_capability_is_not_gated_but_issuing_is(client, dataset, runtime):
    headers = bearer(await login(client, dataset, role="ADMIN"))
    body = b"contenido"
    issued = await client.post("/api/documents/upload-url", headers=headers, json={
        "filename": "plan.txt", "content_type": "text/plain", "size": len(body), "epic_id": str(dataset["a"]["ids"]["epics"])})
    assert issued.status_code == 200, issued.text
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    assert (await client.put(issued.json()["url"], content=body, headers={"Content-Type": "text/plain"})).status_code == 200
    assert_denied(await client.post("/api/documents/upload-url", headers=headers, json={
        "filename": "x.txt", "content_type": "text/plain", "size": 1, "epic_id": str(dataset["a"]["ids"]["epics"])}), "documents")


async def test_plan_change_notice_stays_in_target_company(client, dataset, runtime):
    from app.redis_client import get_redis, tenant_tickets_channel

    redis = await get_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(tenant_tickets_channel(dataset["a"]["client_id"]), tenant_tickets_channel(dataset["b"]["client_id"]))
    operator = bearer(await login(client, dataset, "platform"))
    await client.post(f"/api/platform/clients/{dataset['a']['client_id']}/plan", headers=operator, json={"plan": "BASIC"})
    seen = []
    deadline = asyncio.get_running_loop().time() + 0.5
    while asyncio.get_running_loop().time() < deadline:
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.05)
        if message:
            seen.append((message["channel"], json.loads(message["data"])))
    await pubsub.aclose()
    assert seen == [(tenant_tickets_channel(dataset["a"]["client_id"]), {"type": "PLAN_CHANGED"})]


async def test_basic_creates_and_deletes_projects_and_other_company_cannot_touch_them(client, dataset, runtime):
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    admin = bearer(await login(client, dataset, role="ADMIN"))
    created = await client.post("/api/applications/", headers=admin, json={"name": "Proyecto básico", "color": "#2A62D6"})
    assert created.status_code == 201, created.text
    app_id = created.json()["id"]
    epic = await client.post("/api/epics/", headers=admin, json={"application_id": app_id, "title": "Primera"})
    assert epic.status_code == 201, epic.text
    # Otra empresa: el recurso no existe para ella, ni siquiera para borrarlo.
    other = bearer(await login(client, dataset, label="b", role="ADMIN"))
    assert (await client.delete(f"/api/applications/{app_id}", headers=other)).status_code == 404
    assert (await client.delete(f"/api/applications/{app_id}", headers=admin)).status_code == 204
    assert (await client.get(f"/api/epics/{epic.json()['id']}", headers=admin)).status_code == 404
    listing = await client.get("/api/applications/", headers=admin)
    assert app_id not in {item["id"] for item in listing.json()}
