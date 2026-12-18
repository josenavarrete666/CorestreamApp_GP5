"""Provisiona el motor local de auditoría; nunca imprime contraseñas."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from scripts.audit_collector import INDEX, request_json


def password(name: str) -> str:
    return (Path(os.environ.get("AUDIT_SECRETS_DIR", "/run/secrets")) / name).read_text().strip()


def provision() -> None:
    url = os.environ.get("AUDIT_SEARCH_URL", "http://audit-search:9200")
    admin = password("audit_elastic_password")

    def call(path, method="GET", body=None, allowed=(200, 201)):
        status, response = request_json(url + path, "elastic", admin, method, body)
        if status not in allowed:
            raise RuntimeError(f"audit.provision_status_{status}")
        return status, response

    for attempt in range(60):
        try:
            call("/_cluster/health")
            break
        except Exception:
            if attempt == 59:
                raise
            time.sleep(3)

    call("/_security/user/kibana_system/_password", "POST",
         {"password": password("audit_kibana_password")})
    call("/_security/role/corestream_audit_ingest", "PUT", {
        "cluster": [], "indices": [{"names": [INDEX], "privileges": ["create_doc"]}],
    })
    call("/_security/role/corestream_auditor", "PUT", {
        "cluster": [], "indices": [{"names": [INDEX], "privileges": ["read", "view_index_metadata"]}],
        "applications": [{"application": "kibana-.kibana", "privileges": ["read"],
                          "resources": ["space:default"]}],
    })
    # TRV-08: la única identidad que elimina es la retención, y solo en este índice.
    # delete_by_query exige leer para seleccionar; no puede crear ni modificar eventos.
    call("/_security/role/corestream_audit_retention", "PUT", {
        "cluster": [], "indices": [{"names": [INDEX], "privileges": ["read", "delete"]}],
    })
    # TRV-08: la API exporta con su propia credencial de solo lectura, sin Kibana;
    # el filtro por empresa lo impone la API a partir del token, nunca un parámetro.
    call("/_security/role/corestream_audit_export", "PUT", {
        "cluster": [], "indices": [{"names": [INDEX], "privileges": ["read"]}],
    })
    for user, role, secret in (
        ("audit_ingest", "corestream_audit_ingest", "audit_ingest_password"),
        ("audit_reader", "corestream_auditor", "audit_reader_password"),
        ("audit_retention", "corestream_audit_retention", "audit_retention_password"),
        ("audit_export", "corestream_audit_export", "audit_export_password"),
    ):
        call(f"/_security/user/{user}", "PUT", {
            "password": password(secret), "roles": [role], "enabled": True,
        })
    status, _ = call(f"/{INDEX}", "HEAD", allowed=(200, 404))
    # TRV-01 v2: ampliación aditiva e idempotente, antes de ingerir el campo. No
    # reescribe documentos v1, firmas, cadenas ni checkpoints.
    tenant_fields = {"client_id": {"type": "keyword"}, "target_client_id": {"type": "keyword"}}
    if status == 200:
        call(f"/{INDEX}/_mapping", "PUT", {"properties": tenant_fields})
    if status == 404:
        keywords = ["event_id", "kind", "action", "outcome", "request_id"]
        properties: dict[str, dict] = {name: {"type": "keyword"} for name in keywords}
        properties.update(tenant_fields)
        properties.update({
            "schema_version": {"type": "integer"}, "occurred_at": {"type": "date"},
            "actor": {"properties": {name: {"type": "keyword"}
                                      for name in ("type", "id", "role", "verification")}},
            "source": {"properties": {"ip": {"type": "keyword"}, "user_agent": {"type": "keyword"}}},
            "http": {"properties": {"method": {"type": "keyword"}, "route": {"type": "keyword"},
                                     "status": {"type": "integer"}}},
            "resource": {"properties": {"type": {"type": "keyword"}, "id": {"type": "keyword"}}},
            "details": {"type": "flattened"},
            "integrity": {"properties": {
                **{name: {"type": "keyword"} for name in (
                    "algorithm", "key_id", "stream_id", "previous_hash", "payload_sha256", "signature",
                )}, "sequence": {"type": "long"},
            }},
        })
        call(f"/{INDEX}", "PUT", {
            "settings": {"number_of_shards": 1, "number_of_replicas": 0},
            "mappings": {"dynamic": "strict", "properties": properties},
        })
    print(json.dumps({"event": "audit.provision", "index": INDEX, "status": "ok"}))


def view() -> None:
    url = os.environ.get("AUDIT_CONSOLE_URL", "http://audit-console:5601")
    admin = password("audit_elastic_password")
    status, _ = request_json(url + "/api/data_views/data_view/" + INDEX, "elastic", admin)
    if status == 200:
        print(json.dumps({"event": "audit.data_view", "status": "exists"}))
        return
    if status != 404:
        raise RuntimeError(f"audit.data_view_status_{status}")
    status, _ = request_json(url + "/api/data_views/data_view", "elastic", admin, "POST", {
        "data_view": {"id": "corestream-audit-v1", "title": INDEX, "name": "CoreStream auditoría",
                      "timeFieldName": "occurred_at"}, "override": False,
    })
    if status not in (200, 409):
        raise RuntimeError(f"audit.data_view_status_{status}")
    print(json.dumps({"event": "audit.data_view", "status": "ok"}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("provision", "view"))
    args = parser.parse_args()
    try:
        provision() if args.action == "provision" else view()
    except Exception as exc:
        print(json.dumps({"event": "audit.setup_error", "type": type(exc).__name__}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
