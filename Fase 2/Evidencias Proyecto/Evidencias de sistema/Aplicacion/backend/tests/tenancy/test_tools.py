"""TRV-01.5/.6: herramientas con destino explícito sobre el ensayo multiempresa."""

import json
import os
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.database import get_engine
from app.models import Ticket, User
from app.scripts import create_admin as admin_tool
from app.scripts import create_platform_operator as operator_tool
from app.scripts.tool_target import ToolTargetError, resolve_target
from app.services.auth_service import AuthService
from app.tenancy_schema import Client, PlatformAccount
from scripts import beta_content, dev_accounts
from tests.tenancy.test_context_auth import dataset as dataset
from tests.tenancy.test_context_auth import prepared as prepared
from tests.tenancy.test_context_auth import runtime as runtime

pytestmark = [pytest.mark.skipif(os.environ.get("TRV01_CONTEXT_TESTS") != "1",
                                reason="requiere ensayo multiempresa propio"),
              pytest.mark.asyncio(loop_scope="session")]


def empty_company(runtime, code="tools-co"):
    cid = uuid4()
    with runtime[0].begin() as connection:
        connection.execute(Client.__table__.insert().values(id=cid, code=code, name="Herramientas"))
    return cid


def count_users(runtime, cid):
    table = User.__table__
    with runtime[0].connect() as connection:
        return connection.scalar(sa.select(sa.func.count()).select_from(table).where(table.c.client_id == cid))


async def test_target_is_mandatory_and_never_defaulted(dataset, runtime):
    with pytest.raises(ToolTargetError):
        await resolve_target(None)
    with pytest.raises(ToolTargetError):
        await resolve_target("no-existe")
    with runtime[0].begin() as connection:
        connection.execute(sa.update(Client.__table__).where(Client.__table__.c.code == "company-b").values(status="SUSPENDED"))
    with pytest.raises(ToolTargetError):
        await resolve_target("company-b")
    assert (await resolve_target("company-a")).id == dataset["a"]["client_id"]


async def test_create_admin_is_limited_to_target_company(dataset, runtime):
    cid = empty_company(runtime)
    await admin_tool.create_admin("tool-admin@example.com", "SyntheticTool123!", "Admin", "tools-co")
    assert count_users(runtime, cid) == 1
    assert count_users(runtime, dataset["b"]["client_id"]) == 3
    with pytest.raises(SystemExit):  # Segundo ADMIN en la misma empresa.
        await admin_tool.create_admin("tool-admin2@example.com", "SyntheticTool123!", "Admin", "tools-co")


async def test_create_admin_rejects_email_of_other_company(dataset, runtime):
    cid = empty_company(runtime)
    with pytest.raises(SystemExit):
        await admin_tool.create_admin(dataset["b"]["emails"]["ADMIN"], "SyntheticTool123!", "Admin", "tools-co")
    assert count_users(runtime, cid) == 0


async def test_operator_bootstrap_is_idempotent_and_keeps_credential(dataset, runtime):
    table = PlatformAccount.__table__
    assert await operator_tool.create_operator("OP@example.com", "Operador", "SyntheticPlatform789!") == "created"
    with runtime[0].connect() as connection:
        first = connection.scalar(sa.select(table.c.hashed_password).where(table.c.email == "op@example.com"))
    assert AuthService.verify_password("SyntheticPlatform789!", first)
    assert await operator_tool.create_operator("op@example.com", "Otro", "OtherSyntheticPass000!") == "exists"
    assert await operator_tool.create_operator("op@example.com", "Otro", None) == "exists"
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(table.c.hashed_password).where(table.c.email == "op@example.com")) == first
        assert connection.scalar(sa.select(sa.func.count()).select_from(User.__table__).where(User.__table__.c.email == "op@example.com")) == 0


async def test_operator_requires_password_policy(dataset):
    with pytest.raises(ToolTargetError):
        await operator_tool.create_operator("new@example.com", "Operador", "corta")
    with pytest.raises(ToolTargetError):
        await operator_tool.create_operator("new@example.com", "Operador", None)


@pytest.fixture
def local_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(beta_content, "LOCAL_DIRECTORY", tmp_path)
    return tmp_path


async def test_beta_content_cycle_is_scoped_and_preserves_other_company(dataset, runtime, local_dir, monkeypatch):
    # La herramienta mantiene su lock y la unicidad global en conexiones aparte.
    monkeypatch.setattr(get_engine().pool, "_max_overflow", 2)
    cid = empty_company(runtime)
    await admin_tool.create_admin("beta-admin@example.com", "SyntheticTool123!", "Admin", "tools-co")
    table = User.__table__
    with runtime[0].connect() as connection:
        admin_id = connection.scalar(sa.select(table.c.id).where(table.c.email == "beta-admin@example.com"))
    manifest, admin_file = local_dir / "beta.json", local_dir / "admin.json"
    admin_file.write_text(json.dumps({"admin_id": str(admin_id), "users": {"admin": {
        "email": "beta-admin@example.com", "password": "SyntheticTool123!"}}}), encoding="utf-8")
    dataset_id = uuid4()
    with runtime[0].connect() as connection:
        before = connection.scalar(sa.select(sa.func.count()).select_from(Ticket.__table__))
    result = await beta_content.run("setup", dataset_id, manifest, admin_file, [], "tools-co")
    assert result["verified"] is True and result["counts"]["tickets"] == 9
    assert json.loads(manifest.read_text(encoding="utf-8"))["client_id"] == str(cid)
    with runtime[0].connect() as connection:
        tickets = Ticket.__table__
        assert connection.scalar(sa.select(sa.func.count()).select_from(tickets).where(tickets.c.client_id == cid)) == 9
    # El manifiesto no sirve para otra empresa ni sin destino.
    with pytest.raises(beta_content.ContentError):
        await beta_content.run("check", dataset_id, manifest, None, [], "company-a")
    with pytest.raises(ToolTargetError):
        await beta_content.run("check", dataset_id, manifest)
    assert (await beta_content.run("check", dataset_id, manifest, None, [], "tools-co"))["verified"] is True
    removed = await beta_content.run("cleanup", dataset_id, manifest, None, [], "tools-co")
    assert removed["removed"] is True
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(Ticket.__table__)) == before
    assert count_users(runtime, cid) == 1  # ADMIN conservado.
    assert count_users(runtime, dataset["a"]["client_id"]) == 3


async def test_dev_accounts_never_reach_other_company(dataset, runtime, local_dir):
    credentials = local_dir / "cred.json"
    credentials.write_text(json.dumps([{"email": dataset["b"]["emails"]["ADMIN"], "password": "OtherPassword123!"}]), encoding="utf-8")
    table = User.__table__
    with runtime[0].connect() as connection:
        original = connection.scalar(sa.select(table.c.hashed_password).where(table.c.email == dataset["b"]["emails"]["ADMIN"]))
    result = await dev_accounts.apply(credentials, [], "company-a")
    assert result["accounts_updated"] == [] and result["accounts_missing"] == [dataset["b"]["emails"]["ADMIN"]]
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(table.c.hashed_password).where(table.c.email == dataset["b"]["emails"]["ADMIN"])) == original


async def test_qa_users_only_touch_a_test_company_and_cleanup_by_manifest(dataset, runtime, tmp_path):
    from app.scripts import qa_users

    for code in (None, "company-a", "corestream-demo", "acme-01", "qaz"):
        with pytest.raises(ToolTargetError):
            await qa_users.create_users(code, 3, tmp_path)
    cid = empty_company(runtime, code="pruebas-qa")
    result = await qa_users.create_users("pruebas-qa", 3, tmp_path)
    assert result == {"client_code": "pruebas-qa", "created": 3}
    assert count_users(runtime, cid) == 3
    assert count_users(runtime, dataset["a"]["client_id"]) == 3
    password = (tmp_path / "qa-password").read_text(encoding="utf-8")
    assert qa_users.password_problem(password) is None
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert [u["email"] for u in manifest["users"]] == [f"qa-00{i}@pruebas-qa.example.com" for i in (1, 2, 3)]
    with runtime[0].connect() as connection:
        stored = connection.scalar(sa.select(User.__table__.c.hashed_password).where(User.__table__.c.email == "qa-001@pruebas-qa.example.com"))
    assert AuthService.verify_password(password, stored)
    with pytest.raises(ToolTargetError):  # Un segundo lote exige limpiar antes.
        await qa_users.create_users("pruebas-qa", 3, tmp_path)
    assert await qa_users.cleanup_users("pruebas-qa", tmp_path) == {"client_code": "pruebas-qa", "deleted": 3}
    assert count_users(runtime, cid) == 0 and not (tmp_path / "manifest.json").exists()
    assert count_users(runtime, dataset["a"]["client_id"]) == 3
