"""TRV-01.5: estado empresarial verificable por efectos que corren fuera de HTTP.

Resolutores privados por UUID explícito: no aceptan filtros del llamador ni
entregan sesiones irrestrictas. Un error de BD se propaga: quien entrega efectos
debe fallar cerrado, nunca suponer que la empresa sigue activa.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from app.database import get_engine
from app.tenancy import ClientContext
from app.tenancy_schema import Client


async def load_client(client_id: UUID) -> tuple[ClientContext, str] | None:
    clients = Client.__table__
    statement = select(clients.c.id, clients.c.code, clients.c.name, clients.c.status,
                       clients.c.auth_version, clients.c.plan).where(clients.c.id == client_id)
    async with get_engine().connect() as connection:
        row = (await connection.execute(statement)).mappings().one_or_none()
    if row is None:
        return None
    return ClientContext(row["id"], row["auth_version"], row["code"], row["name"], row["plan"]), row["status"]


async def client_is_current(client: ClientContext) -> bool:
    """Activa y sin cambio de versión desde que se programó el efecto."""
    loaded = await load_client(client.id)
    return loaded is not None and loaded[1] == "ACTIVE" and loaded[0].auth_version == client.auth_version
