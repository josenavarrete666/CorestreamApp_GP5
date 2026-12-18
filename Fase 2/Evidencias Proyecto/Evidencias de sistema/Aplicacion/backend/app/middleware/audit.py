"""Auditoría ASGI de HTTP y handshake/cierre WS; no inspecciona cuerpos."""

from __future__ import annotations

import time
from typing import Any
from uuid import uuid4

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.audit import AuditContext, current, emit, identifier, refresh_route, safe_text
from app.middleware.rate_limit import _client_ip
from app.middleware.request_id import get_request_id


def describe(scope: Scope, context: AuditContext) -> tuple[str | None, str | None]:
    refresh_route(context)
    params = scope.get("path_params", {})
    ids = [(key, identifier(value)) for key, value in params.items()
           if key.endswith("_id") or key == "id"]
    valid = [(key, value) for key, value in ids if value]
    if valid:
        key, value = valid[-1]
        return key.removesuffix("_id"), value
    return None, None


class AuditMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        context = AuditContext(
            source={"ip": _client_ip(Request({**scope, "type": "http"})),
                    "user_agent": safe_text(headers.get("user-agent", ""))},
            method=scope.get("method", "WEBSOCKET"), request_id=get_request_id() or uuid4().hex,
            scope=scope,
        )
        # SQL hooks and auth resolve the same context object, even through dependencies.
        scope.setdefault("state", {})["audit"] = context
        token = current.set(context)
        status = 500
        close_code = None
        accepted = False
        response_started = False
        failed = False
        started = time.monotonic()

        async def capture_send(message: Message) -> None:
            nonlocal status, accepted, close_code, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
            elif message["type"] == "websocket.accept":
                accepted = True
                status = 101
                resource_type, resource_id = describe(scope, context)
                emit("websocket.connect", "success", kind="websocket", http_status=101,
                     resource_type=resource_type, resource_id=resource_id)
            elif message["type"] == "websocket.close":
                close_code = message.get("code", 1000)
                if not accepted:
                    status = 403
            await send(message)

        async def capture_receive() -> Message:
            nonlocal close_code
            message = await receive()
            if message["type"] == "websocket.disconnect":
                close_code = message.get("code", 1000)
            return message

        try:
            await self.app(scope, capture_receive, capture_send)
        except BaseException:
            failed = True
            if not accepted and not response_started:
                status = 500
            raise
        finally:
            resource_type, resource_id = describe(scope, context)
            outcome = "error" if failed or status >= 500 else (
                "denied" if status in {401, 403, 429} else "rejected" if status >= 400 else "success"
            )
            if context.partial or ((context.commits or context.effects) and (failed or status >= 400)):
                outcome = "partial"
            metadata: dict[str, Any] = {
                "commits": context.commits, "duration_ms": int((time.monotonic() - started) * 1000),
            }
            if scope["type"] == "websocket":
                metadata["close_code"] = close_code
            try:
                emit(f"http.{context.action}" if scope["type"] == "http" else "websocket.close",
                     outcome, kind="request" if scope["type"] == "http" else "websocket",
                     http_status=status, resource_type=resource_type, resource_id=resource_id,
                     **metadata)
            finally:
                current.reset(token)
