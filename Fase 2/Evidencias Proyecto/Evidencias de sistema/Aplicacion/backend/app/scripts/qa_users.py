"""Usuarios sintéticos para las pruebas de volumen y de sesiones (docs/plan-pruebas.md, ambiente B).

Solo opera sobre una empresa de pruebas: el código debe empezar con `pruebas` o `qa`, así nunca toca datos
de demostración. Genera una contraseña aleatoria que guarda en un archivo local y nunca imprime, y un
manifiesto con los UUID creados; la limpieza borra exactamente esos UUID y nada más.

Uso, sobre una base multiempresa:
    python -m app.scripts.qa_users create --client-code pruebas-qa --count 50
    python -m app.scripts.qa_users cleanup --client-code pruebas-qa

Archivos (por defecto en /app/.local/qa, que en el host es backend/.local/qa, fuera de Git):
    qa-password    contraseña común de los usuarios sintéticos
    manifest.json  empresa, fecha y lista de {id, email}
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import secrets
import string
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Role, User, UserRole
from app.password_policy import SPECIAL_CHARS, password_problem
from app.scripts.tool_target import (
    ToolTargetError,
    add_client_argument,
    email_taken_globally,
    resolve_target,
    tool_session,
)
from app.services.auth_service import AuthService

DEFAULT_DIR = Path("/app/.local/qa")
MAX_USERS = 200
_TEST_CODE = re.compile(r"^(pruebas|qa)(-[a-z0-9-]+)?$")


def ensure_test_company(code: str | None) -> str:
    """Rechaza cualquier empresa que no sea de pruebas: protege los datos de demostración."""
    if not code or not _TEST_CODE.match(code):
        raise ToolTargetError("Solo se admiten empresas de pruebas: el código debe empezar con 'pruebas' o 'qa'")
    return code


def generate_password(length: int = 24) -> str:
    """Contraseña aleatoria que cumple la regla del servidor (mayúscula, minúscula, número y símbolo)."""
    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits, SPECIAL_CHARS]
    alphabet = "".join(pools)
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(length))
        if password_problem(value) is None:
            return value


def qa_email(code: str, index: int) -> str:
    return f"qa-{index:03d}@{code}.example.com"


def read_or_create_password(directory: Path) -> str:
    path = directory / "qa-password"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    directory.mkdir(parents=True, exist_ok=True)
    password = generate_password()
    path.write_text(password, encoding="utf-8")
    path.chmod(0o600)  # En NTFS no reemplaza las ACL de Windows; el archivo queda fuera de Git.
    return password


async def create_users(code: str, count: int, directory: Path) -> dict:
    code = ensure_test_company(code)
    if not 1 <= count <= MAX_USERS:
        raise ToolTargetError(f"La cantidad debe estar entre 1 y {MAX_USERS}")
    manifest_path = directory / "manifest.json"
    if manifest_path.exists():
        raise ToolTargetError("Ya existe un manifiesto: ejecutar cleanup antes de crear otro lote")
    client = await resolve_target(code)
    if client is None:
        raise ToolTargetError("La base es legacy: las pruebas de volumen usan la instalación multiempresa")
    emails = [qa_email(code, i) for i in range(1, count + 1)]
    for email in emails:
        if await email_taken_globally(email):
            raise ToolTargetError("Ya existe una cuenta con un correo del lote; ejecutar cleanup primero")
    password = read_or_create_password(directory)
    hashed = AuthService.hash_password(password)  # Mismo hash para el lote: bcrypt es lento a propósito.
    created: list[dict] = []
    async with tool_session(client, "qa_users") as db:
        role = (await db.execute(select(Role).where(Role.name == UserRole.DEVELOPER.value))).scalars().first()
        if role is None:
            raise ToolTargetError("El rol DEVELOPER no existe: aplicar las migraciones")
        users = [User(email=email, full_name=f"QA {i:03d}", hashed_password=hashed, role_id=role.id, is_active=True)
                 for i, email in enumerate(emails, start=1)]
        db.add_all(users)
        await db.commit()
        created = [{"id": str(user.id), "email": user.email} for user in users]
    manifest = {"client_code": code, "created_at": datetime.now(timezone.utc).isoformat(), "users": created}
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"client_code": code, "created": len(created)}


async def cleanup_users(code: str, directory: Path) -> dict:
    code = ensure_test_company(code)
    manifest_path = directory / "manifest.json"
    if not manifest_path.exists():
        return {"client_code": code, "deleted": 0, "note": "sin manifiesto"}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("client_code") != code:
        raise ToolTargetError("El manifiesto pertenece a otra empresa")
    ids = [UUID(item["id"]) for item in manifest.get("users", [])]
    client = await resolve_target(code)
    deleted = 0
    async with tool_session(client, "qa_users") as db:
        users = (await db.execute(select(User).where(User.id.in_(ids)))).scalars().all()
        for user in users:
            await db.delete(user)
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise ToolTargetError("Un usuario del lote tiene datos asociados; revisar antes de borrar") from exc
        deleted = len(users)
    manifest_path.unlink()
    return {"client_code": code, "deleted": deleted}


def main() -> None:
    parser = argparse.ArgumentParser(description="Usuarios sintéticos para pruebas de volumen y sesiones.")
    parser.add_argument("action", choices=["create", "cleanup"])
    parser.add_argument("--count", type=int, default=50, help=f"Usuarios a crear (1 a {MAX_USERS})")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="Carpeta local de contraseña y manifiesto")
    add_client_argument(parser)
    args = parser.parse_args()
    try:
        if args.action == "create":
            result = asyncio.run(create_users(args.client_code, args.count, args.dir))
        else:
            result = asyncio.run(cleanup_users(args.client_code, args.dir))
    except ToolTargetError as exc:
        print(f"No se pudo completar: {exc}")
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
