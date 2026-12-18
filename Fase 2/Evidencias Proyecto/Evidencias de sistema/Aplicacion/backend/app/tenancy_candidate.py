"""Aplicación multiempresa TRV-01: ensayo aislado o despliegue explícito.

No sustituye app.main:app. El inicializador de mappers exige un proceso dedicado.
El modo despliegue solo arranca con la activación explícita de `app.multitenant`
y sobre una base en la revisión candidata; nunca se elige por petición.
"""

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import plans
from app.audit import audit_health, configure_audit, emit, system_context
from app.config import get_settings
from app.database import dispose_engine, get_db, get_engine, get_session_maker
from app.logging_config import configure_logging
from app.middleware.audit import AuditMiddleware
from app.middleware.auth import get_current_user
from app.middleware.request_id import RequestIDMiddleware, get_request_id
from app.middleware.tenant_http import (
    FeatureNotInPlan,
    database_error,
    http_db,
    http_error,
    http_user,
    require_feature,
    validate_references,
)
from app.redis_client import close_redis, get_redis, init_redis
from app.routers import (
    analytics,
    applications,
    audit_export,
    devices,
    documents,
    epics,
    incidents,
    invitations,
    meetings,
    notifications,
    platform_auth,
    platform_clients,
    subtasks,
    support_tickets,
    teams,
    tenant_auth,
    tenant_websocket,
    ticket_redirection,
    tickets,
    users,
)
from app.services.device_service import DeviceBindingConflict
from app.services.push_service import drain_pending_push
from app.services.tenant_auth_service import AuthStateError
from app.tenancy import TenantBoundaryError, prepare_candidate_mappers
from app.tenancy_schema import CANDIDATE_REVISION

logger = logging.getLogger("corestream")


async def _require_candidate_revision() -> None:
    async with get_engine().connect() as connection:
        revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
    if revision != CANDIDATE_REVISION:
        raise RuntimeError("TRV-01: la base no está en la revisión multiempresa; no se arranca sobre datos legacy")


def create_candidate_app(*, deployment: bool = False) -> FastAPI:
    settings = get_settings()
    if deployment:
        if os.environ.get("TRV01_ACTIVATION") != "multi":
            raise RuntimeError("TRV-01 requiere activación explícita TRV01_ACTIVATION=multi")
    elif settings.ENVIRONMENT != "test" or os.environ.get("TRV01_SCHEMA_TESTS") != "1":
        raise RuntimeError("TRV-01 candidato requiere proceso de ensayo explícito")
    prepare_candidate_mappers()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging(settings.LOG_LEVEL, settings.GCP_PROJECT_ID)
        configure_audit(settings.AUDIT_SPOOL_DIR, settings.AUDIT_SIGNING_KEY_FILE, settings.AUDIT_REQUIRED,
                        schema_version=2)
        if deployment:
            await _require_candidate_revision()
        with system_context("application.start"):
            emit("application.start", "success", kind="lifecycle")
        await init_redis()
        try:
            yield
        finally:
            await drain_pending_push()
            with system_context("application.stop"):
                emit("application.stop", "success", kind="lifecycle")
            await close_redis()
            await dispose_engine()

    docs_enabled = settings.ENVIRONMENT != "production"
    app = FastAPI(title="CoreStream — multiempresa", lifespan=lifespan,
                  docs_url="/api/docs" if docs_enabled else None,
                  redoc_url="/api/redoc" if docs_enabled else None,
                  openapi_url="/api/openapi.json" if docs_enabled else None)
    app.add_middleware(CORSMiddleware, allow_origins=settings.ALLOWED_ORIGINS, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["*"])
    app.add_middleware(AuditMiddleware)
    app.add_middleware(RequestIDMiddleware)
    app.dependency_overrides[get_db] = http_db
    app.dependency_overrides[get_current_user] = http_user
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(SQLAlchemyError, database_error)
    app.add_exception_handler(TenantBoundaryError, database_error)
    app.include_router(tenant_auth.router)
    app.include_router(platform_auth.router)
    app.include_router(platform_clients.router)
    app.include_router(users.router, prefix="/api/users", dependencies=[Depends(require_feature(plans.TEAM)), Depends(validate_references)])
    app.include_router(invitations.router, dependencies=[Depends(require_feature(plans.TEAM)), Depends(validate_references)])
    app.include_router(applications.router, prefix="/api/applications", dependencies=[Depends(require_feature(plans.PROJECTS)), Depends(validate_references)])
    app.include_router(epics.router, prefix="/api/epics", dependencies=[Depends(require_feature(plans.PROJECTS)), Depends(validate_references)])
    app.include_router(teams.router, dependencies=[Depends(require_feature(plans.TEAM)), Depends(validate_references)])
    app.include_router(ticket_redirection.router, dependencies=[Depends(require_feature(plans.PROJECTS)), Depends(validate_references)])
    app.include_router(tickets.router, prefix="/api/tickets", dependencies=[Depends(require_feature(plans.PROJECTS)), Depends(validate_references)])
    app.include_router(subtasks.router, prefix="/api/tickets/{ticket_id}/subtasks", dependencies=[Depends(require_feature(plans.PROJECTS)), Depends(validate_references)])
    app.include_router(analytics.router, prefix="/api/analytics", dependencies=[Depends(require_feature(plans.ANALYTICS)), Depends(validate_references)])
    app.include_router(documents.router, prefix="/api/documents", dependencies=[Depends(require_feature(plans.DOCUMENTS)), Depends(validate_references)])
    app.include_router(notifications.router, prefix="/api/notifications", dependencies=[Depends(require_feature(plans.NOTIFICATIONS)), Depends(validate_references)])
    app.include_router(devices.router, prefix="/api/devices", dependencies=[Depends(require_feature(plans.NOTIFICATIONS)), Depends(validate_references)])
    app.include_router(tenant_websocket.router, prefix="/api")
    app.include_router(support_tickets.router, prefix="/api/support-tickets", dependencies=[Depends(require_feature(plans.SUPPORT)), Depends(validate_references)])
    app.include_router(incidents.router, prefix="/api", dependencies=[Depends(require_feature(plans.INCIDENTS)), Depends(validate_references)])
    app.include_router(meetings.router, prefix="/api", dependencies=[Depends(require_feature(plans.MEETINGS)), Depends(validate_references)])
    app.include_router(audit_export.router, prefix="/api/audit", dependencies=[Depends(require_feature(plans.AUDIT_EXPORT)), Depends(validate_references)])

    @app.get("/health", tags=["Health"], include_in_schema=False)
    async def health_check_root():
        return {"status": "ok", "service": "CoreStream API"}

    @app.get("/api/health", tags=["Health"])
    async def health_check() -> JSONResponse:
        checks: dict[str, str] = {}
        ok = True
        if settings.AUDIT_SPOOL_DIR:
            checks["audit"] = audit_health()
            ok = checks["audit"] == "ok"
        try:
            async with get_session_maker()() as db:
                await db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = f"error: {type(exc).__name__}"
            ok = False
        try:
            await (await get_redis()).ping()
            checks["redis"] = "ok"
        except Exception as exc:
            checks["redis"] = f"error: {type(exc).__name__}"
            ok = False
        return JSONResponse(status_code=200 if ok else 503, content={
            "status": "ok" if ok else "degraded", "checks": checks,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    @app.get("/api", tags=["Root"])
    async def root():
        return {"app_name": settings.APP_NAME, "version": "1.0.0", "documentation": "/api/docs"}

    @app.exception_handler(AuthStateError)
    async def auth_state_error(request: Request, exc: AuthStateError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "code": exc.code})

    @app.exception_handler(FeatureNotInPlan)
    async def feature_not_in_plan(request: Request, exc: FeatureNotInPlan) -> JSONResponse:
        return JSONResponse(status_code=402, content={
            "detail": "Esta función no está incluida en el plan de tu empresa",
            "code": "FEATURE_NOT_IN_PLAN", "feature": exc.feature,
        })

    @app.exception_handler(DeviceBindingConflict)
    async def device_binding_conflict(request: Request, exc: DeviceBindingConflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={
            "detail": "El dispositivo sigue vinculado a otra sesión", "code": "DEVICE_BINDING_CONFLICT",
        })

    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Error no manejado en %s %s", request.method,
                     getattr(request.scope.get("route"), "path", "unmatched"), exc_info=exc)
        return JSONResponse(status_code=500, headers={"X-Request-ID": get_request_id() or "unknown"},
                            content={"detail": "Error interno del servidor", "request_id": get_request_id()})

    return app
