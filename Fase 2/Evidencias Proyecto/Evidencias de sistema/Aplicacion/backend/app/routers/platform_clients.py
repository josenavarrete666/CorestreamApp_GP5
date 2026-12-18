"""TRV-01.6: API de plataforma. Solo metadatos de empresa y alta inicial del ADMIN."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.schemas.tenancy import (
    PlatformClient,
    PlatformClientCreate,
    PlatformClientList,
    PlatformClientPlanUpdate,
    PlatformClientUpdate,
    PlatformClientWithInvitation,
    PlatformInvitation,
)
from app.services import platform_clients_service as service
from app.services.tenant_auth_service import get_platform_principal
from app.tenancy import PlatformPrincipal

router = APIRouter(prefix="/api/platform/clients", tags=["Plataforma: empresas"])


def _issued(issued: service.IssuedInvitation) -> PlatformInvitation:
    return PlatformInvitation(token=issued.token, invite_path=f"/#/invite/{issued.token}",
                              expires_at=issued.expires_at, email_sent=issued.email_sent)


@router.get("/", response_model=PlatformClientList)
async def list_clients(
    skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    status_filter: Literal["ACTIVE", "SUSPENDED"] | None = Query(None, alias="status"),
    code: str | None = Query(None, min_length=1, max_length=63),
    search: str | None = Query(None, max_length=255),
    principal: PlatformPrincipal = Depends(get_platform_principal),
) -> dict:
    return await service.list_clients(skip=skip, limit=limit, status=status_filter, code=code, search=search)


@router.post("/", response_model=PlatformClientWithInvitation, status_code=status.HTTP_201_CREATED)
async def create_client(
    data: PlatformClientCreate, principal: PlatformPrincipal = Depends(get_platform_principal),
) -> PlatformClientWithInvitation:
    client, issued = await service.create_client(name=data.name, code=data.code, admin_email=data.admin_email,
                                                 plan=data.plan, operator_id=principal.account_id)
    return PlatformClientWithInvitation(client=PlatformClient(**client), invitation=_issued(issued))


@router.get("/{client_id}", response_model=PlatformClient)
async def get_client(client_id: UUID, principal: PlatformPrincipal = Depends(get_platform_principal)) -> dict:
    return await service.get_client(client_id)


@router.patch("/{client_id}", response_model=PlatformClient)
async def update_client(
    client_id: UUID, data: PlatformClientUpdate, principal: PlatformPrincipal = Depends(get_platform_principal),
) -> dict:
    return await service.rename_client(client_id, name=data.name)


@router.post("/{client_id}/plan", response_model=PlatformClient)
async def set_client_plan(
    client_id: UUID, data: PlatformClientPlanUpdate, principal: PlatformPrincipal = Depends(get_platform_principal),
) -> dict:
    return await service.set_client_plan(client_id, data.plan)


@router.post("/{client_id}/suspend", response_model=PlatformClient)
async def suspend_client(client_id: UUID, principal: PlatformPrincipal = Depends(get_platform_principal)) -> dict:
    return await service.suspend_client(client_id)


@router.post("/{client_id}/reactivate", response_model=PlatformClient)
async def reactivate_client(client_id: UUID, principal: PlatformPrincipal = Depends(get_platform_principal)) -> dict:
    return await service.reactivate_client(client_id)


@router.post("/{client_id}/initial-admin-invitation", response_model=PlatformClientWithInvitation)
async def reissue_initial_admin_invitation(
    client_id: UUID, principal: PlatformPrincipal = Depends(get_platform_principal),
) -> PlatformClientWithInvitation:
    client, issued = await service.reissue_initial_invitation(client_id, operator_id=principal.account_id)
    return PlatformClientWithInvitation(client=PlatformClient(**client), invitation=_issued(issued))
