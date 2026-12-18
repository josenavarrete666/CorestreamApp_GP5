"""TRV-08: exportación por empresa y periodo de gracia al cambiar de plan."""

import json
import os
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from app import plans
from app.routers import audit_export
from app.tenancy_schema import Client
from tests.tenancy.test_context_auth import bearer, login
from tests.tenancy.test_context_auth import client as client
from tests.tenancy.test_context_auth import dataset as dataset
from tests.tenancy.test_context_auth import prepared as prepared
from tests.tenancy.test_context_auth import runtime as runtime
from tests.tenancy.test_plans import assert_denied, set_plan_sql

pytestmark = [pytest.mark.skipif(os.environ.get("TRV01_CONTEXT_TESTS") != "1",
                                reason="requiere ensayo multiempresa propio"),
              pytest.mark.asyncio(loop_scope="session")]
EXPORT = "/api/audit/export"


class FakeEngine:
    """Motor simulado: guarda las consultas y devuelve eventos de la empresa pedida."""

    def __init__(self, pages=1, available=True):
        self.bodies = []
        self.pages = pages
        self.available = available

    def __call__(self, url, user, password, method="GET", body=None, timeout=10):
        assert user == "audit_export" and url.endswith("/corestream-audit-v1/_search")
        self.bodies.append(body)
        if not self.available:
            return 503, {}
        client_id = body["query"]["bool"]["filter"][0]["term"]["client_id"]
        page = len(self.bodies)
        size = body["size"] if page < self.pages else 2
        hits = [{"_source": {"event_id": f"{page}-{n}", "client_id": client_id,
                             "integrity": {"signature": "firma"}},
                 "sort": [page, n]} for n in range(size)]
        return 200, {"hits": {"hits": hits}}


@pytest.fixture
def engine(monkeypatch):
    fake = FakeEngine()
    monkeypatch.setattr(audit_export, "_credential", lambda: ("http://motor", "TEST_ONLY"))
    monkeypatch.setattr(audit_export, "request_json", fake)
    return fake


async def test_basic_plan_receives_402(client, dataset, runtime, engine):
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    assert_denied(await client.get(EXPORT, headers=bearer(await login(client, dataset, role="ADMIN"))), "audit_export")
    assert engine.bodies == []


@pytest.mark.parametrize("role", ["DEVELOPER", "TEAM_LEADER"])
async def test_only_admin_exports(client, dataset, engine, role):
    response = await client.get(EXPORT, headers=bearer(await login(client, dataset, role=role)))
    assert response.status_code == 403
    assert engine.bodies == []


async def test_export_is_filtered_by_token_company_and_keeps_signatures(client, dataset, engine):
    own, other = str(dataset["a"]["client_id"]), str(dataset["b"]["client_id"])
    headers = bearer(await login(client, dataset, role="ADMIN"))
    # Un parámetro de empresa ajena no cambia el filtro: la empresa sale del token.
    response = await client.get(EXPORT, headers=headers, params={"client_id": other})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert "attachment" in response.headers["content-disposition"]
    lines = [json.loads(line) for line in response.text.splitlines()]
    assert lines and all(line["client_id"] == own and line["integrity"]["signature"] == "firma" for line in lines)
    assert {body["query"]["bool"]["filter"][0]["term"]["client_id"] for body in engine.bodies} == {own}


async def test_csv_export_is_readable_filtered_and_unsigned(client, dataset, engine):
    own, other = str(dataset["a"]["client_id"]), str(dataset["b"]["client_id"])
    headers = bearer(await login(client, dataset, role="ADMIN"))
    response = await client.get(EXPORT, headers=headers, params={"format": "csv", "client_id": other})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].endswith('.csv"')
    lines = response.text.lstrip("﻿").splitlines()
    assert lines[0].startswith("fecha_utc;accion;resultado")
    assert len(lines) == 3 and "firma" not in response.text
    assert {body["query"]["bool"]["filter"][0]["term"]["client_id"] for body in engine.bodies} == {own}


async def test_xlsx_export_is_a_filtered_workbook(client, dataset, engine):
    import io
    import zipfile

    from app import audit_xlsx

    own, other = str(dataset["a"]["client_id"]), str(dataset["b"]["client_id"])
    engine.pages = 2
    headers = bearer(await login(client, dataset, role="ADMIN"))
    response = await client.get(EXPORT, headers=headers, params={"format": "xlsx", "client_id": other})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == audit_xlsx.MEDIA_TYPE
    assert response.headers["content-disposition"].endswith('.xlsx"')
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
    assert sheet.count("<row ") == audit_export.PAGE_SIZE + 2 + 1 and "firma" not in sheet
    assert {body["query"]["bool"]["filter"][0]["term"]["client_id"] for body in engine.bodies} == {own}


async def test_unknown_export_format_is_422(client, dataset, engine):
    response = await client.get(EXPORT, headers=bearer(await login(client, dataset, role="ADMIN")),
                                params={"format": "pdf"})
    assert response.status_code == 422
    assert engine.bodies == []


async def test_basic_plan_cannot_export_csv_either(client, dataset, runtime, engine):
    set_plan_sql(runtime, dataset, "a", plans.BASIC)
    response = await client.get(EXPORT, headers=bearer(await login(client, dataset, role="ADMIN")),
                                params={"format": "csv"})
    assert_denied(response, "audit_export")
    assert engine.bodies == []


async def test_export_paginates_with_search_after(client, dataset, engine):
    engine.pages = 3
    response = await client.get(EXPORT, headers=bearer(await login(client, dataset, role="ADMIN")))
    assert len(response.text.splitlines()) == 2 * audit_export.PAGE_SIZE + 2
    assert "search_after" not in engine.bodies[0] and engine.bodies[1]["search_after"] == [1, audit_export.PAGE_SIZE - 1]


async def test_period_validation(client, dataset, engine):
    headers = bearer(await login(client, dataset, role="ADMIN"))
    assert (await client.get(EXPORT, headers=headers, params={"from": "2026-11-10", "to": "2026-11-01"})).status_code == 422
    assert (await client.get(EXPORT, headers=headers, params={"from": "2024-01-01", "to": "2026-01-01"})).status_code == 422
    response = await client.get(EXPORT, headers=headers, params={"from": "2026-11-01", "to": "2026-11-02"})
    assert response.status_code == 200
    window = engine.bodies[-1]["query"]["bool"]["filter"][1]["range"]["occurred_at"]
    assert window == {"gte": "2026-11-01T00:00:00+00:00", "lt": "2026-11-03T00:00:00+00:00"}


async def test_engine_unavailable_is_503_not_an_empty_file(client, dataset, engine):
    engine.available = False
    response = await client.get(EXPORT, headers=bearer(await login(client, dataset, role="ADMIN")))
    assert response.status_code == 503


async def test_export_not_configured_is_503(client, dataset, monkeypatch):
    monkeypatch.setattr(audit_export, "_credential", lambda: None)
    response = await client.get(EXPORT, headers=bearer(await login(client, dataset, role="ADMIN")))
    assert response.status_code == 503


def _hold(runtime, dataset, label="a"):
    table = Client.__table__
    with runtime[0].connect() as connection:
        return connection.execute(sa.select(table.c.retention_hold_days, table.c.retention_hold_until)
                                  .where(table.c.id == dataset[label]["client_id"])).one()


async def test_downgrade_records_grace_and_upgrade_clears_it(client, dataset, runtime):
    operator = bearer(await login(client, dataset, "platform"))
    url = f"/api/platform/clients/{dataset['a']['client_id']}/plan"
    assert (await client.post(url, headers=operator, json={"plan": "BASIC"})).status_code == 200
    days, until = _hold(runtime, dataset)
    now = datetime.now(timezone.utc)
    assert days == 365 and now + timedelta(days=29) < until <= now + timedelta(days=30, minutes=1)
    assert _hold(runtime, dataset, "b") == (None, None)  # La otra empresa no cambia.
    # Repetir el mismo plan es idempotente y no extiende la gracia.
    assert (await client.post(url, headers=operator, json={"plan": "BASIC"})).status_code == 200
    assert _hold(runtime, dataset) == (days, until)
    assert (await client.post(url, headers=operator, json={"plan": "PROFESSIONAL"})).status_code == 200
    assert _hold(runtime, dataset) == (None, None)


async def test_inconsistent_grace_is_rejected_by_the_database(runtime, dataset):
    table = Client.__table__
    with pytest.raises(sa.exc.IntegrityError):
        with runtime[0].begin() as connection:
            connection.execute(sa.update(table).where(table.c.id == dataset["a"]["client_id"])
                               .values(retention_hold_days=365, retention_hold_until=None))
