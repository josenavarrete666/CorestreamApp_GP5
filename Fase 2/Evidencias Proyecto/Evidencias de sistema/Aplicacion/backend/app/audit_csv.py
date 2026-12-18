"""Vista legible de la exportación de auditoría: una fila por evento, columnas planas.

El NDJSON firmado sigue siendo la evidencia verificable; este CSV es solo para leer
(por ejemplo en Excel), así que no incluye el bloque `integrity`. Usa `;` como
separador, que es el que espera Excel con configuración regional en español, y
neutraliza celdas que una planilla interpretaría como fórmula.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from typing import Any

BOM = "﻿"
DELIMITER = ";"
COLUMNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("fecha_utc", ("occurred_at",)),
    ("accion", ("action",)),
    ("resultado", ("outcome",)),
    ("tipo", ("kind",)),
    ("rol", ("actor", "role")),
    ("actor_id", ("actor", "id")),
    ("actor_tipo", ("actor", "type")),
    ("metodo", ("http", "method")),
    ("ruta", ("http", "route")),
    ("estado_http", ("http", "status")),
    ("recurso", ("resource", "type")),
    ("recurso_id", ("resource", "id")),
    ("motivo", ("details", "reason")),
    ("ip", ("source", "ip")),
    ("navegador", ("source", "user_agent")),
    ("request_id", ("request_id",)),
    ("event_id", ("event_id",)),
)
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def raw_value(event: Mapping[str, Any], path: tuple[str, ...]) -> str:
    """Valor plano de un campo anidado; vacío si falta o la forma no es la esperada."""
    current: Any = event
    for key in path:
        if not isinstance(current, Mapping):
            return ""
        current = current.get(key)
    return "" if current is None else str(current)


def _value(event: Mapping[str, Any], path: tuple[str, ...]) -> str:
    text = raw_value(event, path)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def _line(values: list[str]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, delimiter=DELIMITER, lineterminator="\r\n").writerow(values)
    return buffer.getvalue()


def header() -> str:
    """Primera línea del archivo, con BOM para que Excel lo abra como UTF-8."""
    return BOM + _line([name for name, _ in COLUMNS])


def row(event: Mapping[str, Any]) -> str:
    return _line([_value(event, path) for _, path in COLUMNS])
