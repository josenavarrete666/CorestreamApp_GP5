"""Vista CSV legible de la exportación de auditoría."""

import csv
import io

from app import audit_csv

EVENT = {
    "occurred_at": "2026-11-29T22:28:01.811+00:00", "action": "http.login", "outcome": "denied",
    "kind": "request", "event_id": "e-1", "request_id": "r-1",
    "actor": {"type": "anonymous", "id": None, "role": None},
    "http": {"method": "POST", "route": "/api/auth/login", "status": 401},
    "resource": {"type": None, "id": None}, "details": {"reason": "invalid_credentials"},
    "source": {"ip": "127.0.0.1", "user_agent": "Mozilla/5.0; Edge"},
    "client_id": "c-1", "integrity": {"signature": "firma"},
}


def parse(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text), delimiter=audit_csv.DELIMITER))


def test_header_has_bom_and_flat_spanish_columns():
    text = audit_csv.header()
    assert text.startswith(audit_csv.BOM)
    names = parse(text.removeprefix(audit_csv.BOM))[0]
    assert names[:5] == ["fecha_utc", "accion", "resultado", "tipo", "rol"]
    assert "integrity" not in names and "signature" not in names


def test_row_flattens_nested_fields_and_leaves_missing_ones_empty():
    values = dict(zip([name for name, _ in audit_csv.COLUMNS], parse(audit_csv.row(EVENT))[0], strict=True))
    assert values["accion"] == "http.login" and values["resultado"] == "denied"
    assert values["metodo"] == "POST" and values["ruta"] == "/api/auth/login" and values["estado_http"] == "401"
    assert values["motivo"] == "invalid_credentials"
    # El separador dentro de un valor queda entre comillas, no rompe la fila.
    assert values["navegador"] == "Mozilla/5.0; Edge"
    assert values["rol"] == "" and values["actor_id"] == "" and values["recurso"] == ""
    assert "firma" not in audit_csv.row(EVENT)


def test_cells_that_look_like_formulas_are_neutralized():
    event = {**EVENT, "source": {"ip": "127.0.0.1", "user_agent": "=HYPERLINK(\"x\")"}}
    values = parse(audit_csv.row(event))[0]
    assert values[[name for name, _ in audit_csv.COLUMNS].index("navegador")].startswith("'=")


def test_row_tolerates_unexpected_shapes():
    assert parse(audit_csv.row({"actor": "no-es-objeto"}))[0] == [""] * len(audit_csv.COLUMNS)
