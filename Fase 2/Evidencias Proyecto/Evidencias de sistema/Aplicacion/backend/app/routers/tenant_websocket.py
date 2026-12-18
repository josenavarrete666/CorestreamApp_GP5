"""WebSocket empresarial TRV-01.5: misma forma externa, canales y contexto del ticket.

La empresa y su versión provienen solo del ticket de un uso. Una tarea revalida la
cuenta y la empresa de forma periódica; el aviso Redis solo adelanta esa comprobación.
Perder el aviso o la capacidad de revalidar cierra la conexión: nunca la deja viva.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from app.audit import emit, set_actor
from app.config import get_settings
from app.redis_client import (
    consume_tenant_ws_ticket,
    tenant_control_channel,
    tenant_tickets_channel,
    tenant_user_channel,
)
from app.routers.websocket import (
    IDLE_SENTINEL,
    WS_CLOSE_IDLE,
    _forward_redis_messages,
    _listen_for_client,
    manager,
)
from app.services.tenant_auth_service import ws_context_state

logger = logging.getLogger(__name__)
router = APIRouter(tags=["WebSocket"])

WS_CLOSE_INVALID_CONTEXT = 4401
WS_CLOSE_CLIENT_SUSPENDED = 4403
REVALIDATION_TIMEOUT_SECONDS = 5.0
_CLOSE_CODES = {"suspended": WS_CLOSE_CLIENT_SUSPENDED, "invalid": WS_CLOSE_INVALID_CONTEXT}


async def _revalidate(user_id: UUID, client_id: UUID, auth_version: int) -> str:
    return await asyncio.wait_for(ws_context_state(user_id, client_id, auth_version),
                                  timeout=REVALIDATION_TIMEOUT_SECONDS)


async def _watch_context(control, user_id: UUID, client_id: UUID, auth_version: int, interval: float) -> str:
    """Termina con el estado no activo; cualquier excepción provoca cierre 1011."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + interval
    while True:
        remaining = deadline - loop.time()
        message = await control.get_message(ignore_subscribe_messages=True, timeout=max(remaining, 0.01))
        if message is None and loop.time() < deadline:
            continue  # Confirmación de subscribe: conserva el plazo.
        state = await _revalidate(user_id, client_id, auth_version)
        if state != "active":
            return state
        deadline = loop.time() + interval


def _failure(result: object) -> bool:
    return isinstance(result, BaseException) and not isinstance(
        result, (WebSocketDisconnect, asyncio.CancelledError))


@router.websocket("/ws/{user_id}")
async def websocket_notifications(websocket: WebSocket, user_id: str, ticket: Optional[str] = Query(None)) -> None:
    capability = await consume_tenant_ws_ticket(ticket) if ticket else None
    if capability is None or capability["user_id"] != user_id:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Ticket inválido o expirado")
        return
    subject, client_id, auth_version = UUID(user_id), UUID(capability["client_id"]), capability["auth_version"]
    set_actor(subject, None, "websocket_ticket", client_id=client_id)
    try:
        state = await _revalidate(subject, client_id, auth_version)
    except Exception:
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return
    if state != "active":
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Contexto no válido")
        return

    settings = get_settings()
    redis_client = await manager.init_redis()
    await manager.connect(websocket, user_id)
    channel = tenant_user_channel(client_id, subject)
    updates = tenant_tickets_channel(client_id)
    pubsub = redis_client.pubsub()
    control = redis_client.pubsub()
    await pubsub.subscribe(channel, updates)
    await control.subscribe(tenant_control_channel(client_id))
    emit("websocket.subscribe", "success", kind="websocket", resource_type="users", resource_id=subject)
    await websocket.send_json({"type": "connected", "message": f"Conectado exitosamente. Usuario ID: {user_id}",
                               "timestamp": datetime.now(timezone.utc).isoformat()})

    redis_task = asyncio.create_task(_forward_redis_messages(pubsub, websocket, user_id, updates))
    client_task = asyncio.create_task(_listen_for_client(websocket, user_id, float(settings.WS_IDLE_TIMEOUT_SECONDS)))
    watch_task = asyncio.create_task(_watch_context(
        control, subject, client_id, auth_version, float(settings.WS_CONTEXT_REVALIDATE_SECONDS)))
    tasks = (redis_task, client_task, watch_task)
    try:
        await asyncio.wait(set(tasks), return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        manager.disconnect(websocket, user_id)
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel, updates)
            await pubsub.close()
            await control.unsubscribe()
            await control.close()
        for result in results:
            if _failure(result):
                logger.error("Tarea WS empresarial terminó con %s", type(result).__name__)
        with contextlib.suppress(Exception):
            if results[2] in _CLOSE_CODES:
                emit("websocket.context_closed", "denied", kind="websocket", resource_type="users",
                     resource_id=subject, reason=results[2])
                await websocket.close(code=_CLOSE_CODES[results[2]], reason="Sesión empresarial no vigente")
            elif results[1] == IDLE_SENTINEL:
                await websocket.close(code=WS_CLOSE_IDLE, reason="Inactividad")
            elif _failure(results[0]) or _failure(results[2]):
                await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
