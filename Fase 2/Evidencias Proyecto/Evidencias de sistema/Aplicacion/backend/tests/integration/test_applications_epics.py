"""Alta y baja de aplicaciones y épicas: permisos por rol, validaciones, cascada y auditoría."""

import logging

import pytest

from app import audit

pytestmark = pytest.mark.asyncio(loop_scope="session")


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


async def test_epicas_reciben_orden_consecutivo(client, leader_headers, application):
    orders = []
    for title in ("Primera", "Segunda", "Tercera"):
        res = await client.post(
            "/api/epics/", json={"application_id": application["id"], "title": title}, headers=leader_headers
        )
        assert res.status_code == 201, res.text[:300]
        orders.append(res.json()["order_index"])
    assert orders == [0, 1, 2]


async def test_admin_y_lider_crean_aplicacion_y_developer_no(client, admin_headers, leader_headers, dev_headers):
    for headers, status in ((admin_headers, 201), (leader_headers, 201), (dev_headers, 403)):
        res = await client.post("/api/applications/", json={"name": f"App {status} {id(headers)}"}, headers=headers)
        assert res.status_code == status, res.text[:300]


async def test_nombre_repetido_responde_409(client, admin_headers, application):
    res = await client.post("/api/applications/", json={"name": application["name"]}, headers=admin_headers)
    assert res.status_code == 409


async def test_aplicacion_rechaza_color_y_descripcion_invalidos(client, admin_headers):
    base = {"name": "Validaciones"}
    assert (await client.post("/api/applications/", json={**base, "color": "azul"}, headers=admin_headers)).status_code == 422
    assert (await client.post("/api/applications/", json={**base, "color": "#12345"}, headers=admin_headers)).status_code == 422
    too_long = {**base, "description": "x" * 1001}
    assert (await client.post("/api/applications/", json=too_long, headers=admin_headers)).status_code == 422
    exact = {**base, "description": "x" * 1000}
    assert (await client.post("/api/applications/", json=exact, headers=admin_headers)).status_code == 201


async def test_epica_rechaza_descripcion_mas_larga_que_la_columna(client, leader_headers, application):
    body = {"application_id": application["id"], "title": "Larga"}
    assert (await client.post("/api/epics/", json={**body, "description": "x" * 2001}, headers=leader_headers)).status_code == 422
    assert (await client.post("/api/epics/", json={**body, "description": "x" * 2000}, headers=leader_headers)).status_code == 201


async def test_solo_admin_borra_aplicacion_y_epica(client, leader_headers, dev_headers, application, epic):
    for headers in (leader_headers, dev_headers):
        assert (await client.delete(f"/api/applications/{application['id']}", headers=headers)).status_code == 403
        assert (await client.delete(f"/api/epics/{epic['id']}", headers=headers)).status_code == 403


async def test_borrar_aplicacion_arrastra_epicas_y_tickets_y_audita_el_alcance(
    client, admin_headers, events, application, epic, ticket,
):
    res = await client.delete(
        f"/api/applications/{application['id']}", headers={**admin_headers, "X-Request-ID": "delete-app-scope"}
    )
    assert res.status_code == 204
    assert (await client.get(f"/api/applications/{application['id']}", headers=admin_headers)).status_code == 404
    assert (await client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers)).status_code == 404
    assert (await client.get(f"/api/epics/{epic['id']}", headers=admin_headers)).status_code == 404

    own = [e for e in events if e["request_id"] == "delete-app-scope"]
    deleted = next(e for e in own if e["action"] == "application.delete")
    assert deleted["outcome"] == "success"
    assert deleted["resource"] == {"type": "applications", "id": application["id"]}
    assert deleted["details"]["deleted_epics"] == 1 and deleted["details"]["deleted_tickets"] == 1
    assert "name" not in str(deleted["details"]) and application["name"] not in str(own)


async def test_borrar_epica_audita_los_tickets_perdidos(client, admin_headers, events, epic, ticket):
    res = await client.delete(f"/api/epics/{epic['id']}", headers={**admin_headers, "X-Request-ID": "delete-epic-scope"})
    assert res.status_code == 204
    own = [e for e in events if e["request_id"] == "delete-epic-scope"]
    deleted = next(e for e in own if e["action"] == "epic.delete")
    assert deleted["resource"]["type"] == "epics" and deleted["details"]["deleted_tickets"] == 1


async def test_borrar_aplicacion_inexistente_responde_404(client, admin_headers):
    res = await client.delete("/api/applications/00000000-0000-4000-8000-000000000000", headers=admin_headers)
    assert res.status_code == 404
