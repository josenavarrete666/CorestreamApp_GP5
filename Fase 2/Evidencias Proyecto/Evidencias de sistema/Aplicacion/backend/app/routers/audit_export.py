"""TRV-08: exportación de la auditoría de la propia empresa en NDJSON o CSV.

Solo multiempresa, ADMIN y plan con `audit_export` (lo aplica la factory). La empresa
sale siempre del token: no hay parámetro de empresa. En NDJSON cada línea es el
evento tal como se firmó, con su bloque `integrity`, para que un auditor externo
verifique firma y cadena con la clave pública de la instalación. CSV y Excel son vistas
legibles de los mismos eventos, sin firma (`app/audit_csv.py`, `app/audit_xlsx.py`).
La exportación se audita.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit_csv, audit_xlsx
from app.audit import canonical, emit
from app.config import get_settings
from app.database import get_db
from app.middleware.auth import require_role
from app.models import UserRole
from app.plans import retention_days
from app.tenancy import tenant_client
from scripts.audit_collector import INDEX, request_json

router = APIRouter(tags=["Auditoría"])

USER = "audit_export"
PAGE_SIZE = 500
MAX_EVENTS = 200_000
MAX_SPAN_DAYS = 366


@dataclass
class _ExportState:
    """Cantidad exportada y resultado, para el evento `audit.export` al terminar."""

    exported: int = 0
    outcome: str = "success"


def _credential() -> tuple[str, str] | None:
    settings = get_settings()
    if not settings.AUDIT_SEARCH_URL or not settings.AUDIT_EXPORT_PASSWORD_FILE:
        return None
    try:
        password = Path(settings.AUDIT_EXPORT_PASSWORD_FILE).read_text().strip()
    except OSError:
        return None
    return settings.AUDIT_SEARCH_URL.rstrip("/"), password


def _query(client_id: str, start: datetime, end: datetime, after: list[Any] | None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "size": PAGE_SIZE,
        "sort": [{"occurred_at": "asc"}, {"event_id": "asc"}],
        "query": {"bool": {"filter": [
            {"term": {"client_id": client_id}},
            {"range": {"occurred_at": {"gte": start.isoformat(), "lt": end.isoformat()}}},
        ]}},
    }
    if after:
        body["search_after"] = after
    return body


async def _page(url: str, password: str, body: dict[str, Any]) -> list[dict[str, Any]]:
    status, response = await asyncio.to_thread(request_json, f"{url}/{INDEX}/_search", USER, password, "POST", body)
    if status != 200:
        raise RuntimeError(f"audit.export_status_{status}")
    return list(response.get("hits", {}).get("hits", []))


@router.get("/export", summary="Exportar la auditoría de mi empresa (NDJSON firmado, CSV o Excel)")
async def export_audit(
    date_from: date | None = Query(None, alias="from", description="Primer día incluido (UTC)"),
    date_to: date | None = Query(None, alias="to", description="Último día incluido (UTC)"),
    export_format: Literal["ndjson", "csv", "xlsx"] = Query(
        "ndjson", alias="format",
        description="ndjson: eventos firmados; csv y xlsx: columnas planas para leer"),
    current_user=Depends(require_role([UserRole.ADMIN])),
    db: AsyncSession = Depends(get_db),
) -> Response:
    client = tenant_client(db)
    if client is None:
        raise HTTPException(404, "Recurso no encontrado")
    today = datetime.now(timezone.utc).date()
    last = date_to or today
    first = date_from or last - timedelta(days=(retention_days(client.plan) or 30) - 1)
    if first > last:
        raise HTTPException(422, "El inicio del periodo no puede ser posterior al término")
    if (last - first).days + 1 > MAX_SPAN_DAYS:
        raise HTTPException(422, f"El periodo no puede superar {MAX_SPAN_DAYS} días")
    credential = _credential()
    if credential is None:
        raise HTTPException(503, "La exportación de auditoría no está disponible en esta instalación")
    url, password = credential
    start = datetime.combine(first, time.min, tzinfo=timezone.utc)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=timezone.utc)
    client_id = str(client.id)
    try:
        # La primera página se pide antes de responder: un motor caído es un 503, no un archivo vacío.
        first_page = await _page(url, password, _query(client_id, start, end, None))
    except Exception as exc:
        emit("audit.export", "error", kind="export", resource_type="audit_events", reason="engine_unavailable")
        raise HTTPException(503, "La exportación de auditoría no está disponible en este momento") from exc

    state = _ExportState()

    async def sources() -> AsyncIterator[dict[str, Any]]:
        """Eventos de la empresa en orden, paginados, con el tope por archivo."""
        page = first_page
        while page:
            for hit in page:
                if state.exported >= MAX_EVENTS:
                    state.outcome = "partial"
                    return
                yield hit["_source"]
                state.exported += 1
            if len(page) < PAGE_SIZE:
                return
            page = await _page(url, password, _query(client_id, start, end, page[-1]["sort"]))

    def record() -> None:
        emit("audit.export", state.outcome, kind="export", resource_type="audit_events",
             change_count=state.exported, operation=export_format)

    filename = f"corestream-auditoria-{client.code}-{first.isoformat()}-{last.isoformat()}.{export_format}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"}

    if export_format == "xlsx":
        # Un libro de Excel no se puede emitir por partes: se arma completo y luego se envía.
        try:
            events = [source async for source in sources()]
            content = await asyncio.to_thread(audit_xlsx.workbook, events)
        except Exception:
            state.outcome = "error"
            raise
        finally:
            record()
        return Response(content, media_type=audit_xlsx.MEDIA_TYPE, headers=headers)

    csv_mode = export_format == "csv"

    async def lines() -> AsyncIterator[bytes]:
        try:
            if csv_mode:
                yield audit_csv.header().encode()
            async for source in sources():
                yield audit_csv.row(source).encode() if csv_mode else canonical(source) + b"\n"
        except Exception:
            state.outcome = "error"
            raise
        finally:
            record()

    media_type = "text/csv; charset=utf-8" if csv_mode else "application/x-ndjson"
    return StreamingResponse(lines(), media_type=media_type, headers=headers)
