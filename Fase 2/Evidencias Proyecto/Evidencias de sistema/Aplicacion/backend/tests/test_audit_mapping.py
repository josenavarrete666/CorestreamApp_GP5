"""TRV-01 v2: la ampliación del mapping es aditiva e idempotente, sin motor real."""

from scripts import audit_admin


def provision(monkeypatch, tmp_path, *, index_exists):
    for name in ("audit_elastic_password", "audit_kibana_password", "audit_ingest_password", "audit_reader_password",
                 "audit_retention_password", "audit_export_password"):
        (tmp_path / name).write_text("synthetic")
    monkeypatch.setenv("AUDIT_SECRETS_DIR", str(tmp_path))
    calls = []

    def fake(url, user, password, method="GET", body=None, timeout=10):
        calls.append((url.removeprefix("http://audit-search:9200"), method, body))
        if method == "HEAD":
            return (200 if index_exists else 404), {}
        return 200, {}
    monkeypatch.setattr(audit_admin, "request_json", fake)
    audit_admin.provision()
    return calls


def test_existing_index_only_receives_additive_fields(monkeypatch, tmp_path):
    calls = provision(monkeypatch, tmp_path, index_exists=True)
    mapped = [call for call in calls if call[0].endswith("/_mapping")]
    assert len(mapped) == 1 and mapped[0][1] == "PUT"
    assert set(mapped[0][2]["properties"]) == {"client_id", "target_client_id"}
    assert not any(call[1] == "PUT" and call[0] == f"/{audit_admin.INDEX}" for call in calls)
    assert not any(call[1] == "DELETE" for call in calls)


def test_new_index_is_strict_and_includes_company_fields(monkeypatch, tmp_path):
    calls = provision(monkeypatch, tmp_path, index_exists=False)
    created = next(call for call in calls if call[1] == "PUT" and call[0] == f"/{audit_admin.INDEX}")
    assert created[2]["mappings"]["dynamic"] == "strict"
    assert {"client_id", "target_client_id", "actor"} <= set(created[2]["mappings"]["properties"])


def test_only_retention_role_can_delete_and_export_is_read_only(monkeypatch, tmp_path):
    """TRV-08: borrar es exclusivo de la retención; la API solo lee para exportar."""
    calls = provision(monkeypatch, tmp_path, index_exists=True)
    roles = {call[0].removeprefix("/_security/role/"): call[2] for call in calls
             if call[0].startswith("/_security/role/")}
    privileges = {name: set(role["indices"][0]["privileges"]) for name, role in roles.items()}
    assert privileges["corestream_audit_retention"] == {"read", "delete"}
    assert privileges["corestream_audit_export"] == {"read"}
    assert [name for name, granted in privileges.items() if "delete" in granted] == ["corestream_audit_retention"]
    assert all(role["indices"][0]["names"] == [audit_admin.INDEX] and not role["cluster"] for role in roles.values())
    users = {call[0].removeprefix("/_security/user/"): call[2]["roles"] for call in calls
             if call[0].startswith("/_security/user/") and call[2] and "roles" in call[2]}
    assert users["audit_retention"] == ["corestream_audit_retention"]
    assert users["audit_export"] == ["corestream_audit_export"]
