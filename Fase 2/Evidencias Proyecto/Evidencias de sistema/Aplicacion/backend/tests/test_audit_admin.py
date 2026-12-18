"""La preparación de consulta es repetible y conserva una vista existente."""

import pytest

from scripts import audit_admin


@pytest.mark.parametrize("exists", [True, False])
def test_data_view_setup_does_not_overwrite_existing_configuration(monkeypatch, exists):
    calls = []

    def request(url, user, password, method="GET", body=None):
        calls.append((url, method, body))
        return (200 if exists else 404, {}) if method == "GET" else (200, {})

    monkeypatch.setattr(audit_admin, "password", lambda name: "TEST_ONLY")
    monkeypatch.setattr(audit_admin, "request_json", request)
    audit_admin.view()
    assert calls[0][1] == "GET"
    assert len(calls) == (1 if exists else 2)
    if not exists:
        assert calls[1][2]["override"] is False
        assert calls[1][2]["data_view"]["timeFieldName"] == "occurred_at"
