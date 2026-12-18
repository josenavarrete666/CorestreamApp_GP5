"""
Pruebas de integración del flujo de invitaciones: solo el ADMIN invita, lista
y reenvía (ver docs/roles-permisos.md). El aceptar es público y exige una
contraseña con la misma complejidad que el cambio de contraseña.
"""

import uuid

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")

STRONG_PASSWORD = "Clave-Nueva1!"


def _unique_email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@duoc.cl"


async def test_admin_puede_invitar_con_cualquier_rol(client, admin_headers):
    for role in ("ADMIN", "TEAM_LEADER", "DEVELOPER"):
        res = await client.post(
            "/api/invitations/",
            json={"email": _unique_email("admin-invita"), "role": role},
            headers=admin_headers,
        )
        assert res.status_code == 201, res.text[:300]
        assert res.json()["role"] == role
        assert res.json()["invite_url"].endswith(f"/#/invite/{res.json()['token']}")


async def test_leader_y_developer_no_pueden_invitar(client, leader_headers, dev_headers):
    for headers in (leader_headers, dev_headers):
        res = await client.post(
            "/api/invitations/",
            json={"email": _unique_email("sin-permiso"), "role": "DEVELOPER"},
            headers=headers,
        )
        assert res.status_code == 403


async def test_admin_ve_las_invitaciones_pendientes(client, admin_headers):
    email = _unique_email("pendiente")
    await client.post("/api/invitations/", json={"email": email, "role": "DEVELOPER"}, headers=admin_headers)

    res = await client.get("/api/invitations/pending", headers=admin_headers)
    assert res.status_code == 200
    assert email in {inv["email"] for inv in res.json()}


async def test_leader_y_developer_no_pueden_listar_ni_reenviar(client, leader_headers, dev_headers):
    for headers in (leader_headers, dev_headers):
        assert (await client.get("/api/invitations/pending", headers=headers)).status_code == 403
        res = await client.post(f"/api/invitations/{uuid.uuid4()}/resend", headers=headers)
        assert res.status_code == 403


async def test_admin_reenvia_con_token_nuevo(client, admin_headers):
    creada = await client.post(
        "/api/invitations/", json={"email": _unique_email("reenvia"), "role": "DEVELOPER"}, headers=admin_headers
    )
    original_token = creada.json()["token"]

    res = await client.post(f"/api/invitations/{creada.json()['id']}/resend", headers=admin_headers)
    assert res.status_code == 200, res.text[:300]
    # El token original nunca se guarda en claro: no hay forma de reenviar el mismo enlace.
    assert res.json()["token"] != original_token


async def test_invitacion_duplicada_responde_409(client, admin_headers):
    email = _unique_email("duplicada")
    body = {"email": email, "role": "DEVELOPER"}
    assert (await client.post("/api/invitations/", json=body, headers=admin_headers)).status_code == 201
    assert (await client.post("/api/invitations/", json=body, headers=admin_headers)).status_code == 409


async def test_aceptar_rechaza_contrasena_debil(client, admin_headers):
    creada = await client.post(
        "/api/invitations/", json={"email": _unique_email("debil"), "role": "DEVELOPER"}, headers=admin_headers
    )
    token = creada.json()["token"]

    for weak in ("corta1!", "sinmayuscula1!", "SINMINUSCULA1!", "SinNumeros!!", "SinSimbolo123"):
        res = await client.post(
            f"/api/invitations/{token}/accept", json={"full_name": "Nuevo Usuario", "password": weak}
        )
        assert res.status_code == 422, weak


async def test_aceptar_crea_la_cuenta_una_sola_vez(client, admin_headers):
    email = _unique_email("acepta")
    creada = await client.post(
        "/api/invitations/", json={"email": email, "role": "DEVELOPER"}, headers=admin_headers
    )
    token = creada.json()["token"]
    payload = {"full_name": "Nuevo Usuario", "password": STRONG_PASSWORD}

    assert (await client.post(f"/api/invitations/{token}/accept", json=payload)).status_code == 201
    assert (await client.post(f"/api/invitations/{token}/accept", json=payload)).status_code == 410

    login = await client.post("/api/auth/login", json={"email": email, "password": STRONG_PASSWORD})
    assert login.status_code == 200, login.text[:300]
