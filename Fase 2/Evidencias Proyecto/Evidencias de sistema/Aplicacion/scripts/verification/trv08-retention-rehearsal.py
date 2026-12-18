"""Ensayo TRV-08 contra un Elasticsearch desechable: provisión real y borrado por empresa.

Datos y contraseñas sintéticos; no toca la instalación. Ver guides/pruebas-trv08.md.
"""
import json, os, time
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from app import plans
from scripts import audit_admin
from scripts.audit_collector import INDEX, request_json
from scripts.audit_retention import ClientPolicy, Engine, purge

URL = os.environ["AUDIT_SEARCH_URL"]
for name in ("audit_elastic_password", "audit_kibana_password", "audit_ingest_password", "audit_reader_password",
             "audit_retention_password", "audit_export_password"):
    open(f"/tmp/secrets/{name}", "w").write("TEST-" + name)
audit_admin.provision()
now = datetime.now(timezone.utc)
basic, pro, grace = uuid4(), uuid4(), uuid4()
docs = []
for client, ages in ((basic, (10, 40, 400)), (pro, (10, 40, 400)), (grace, (10, 40, 400)), (None, (10, 40, 400))):
    for age in ages:
        doc = {"event_id": str(uuid4()), "occurred_at": (now - timedelta(days=age)).isoformat(timespec="milliseconds"),
               "action": "prueba", "schema_version": 2}
        if client:
            doc["client_id"] = str(client)
        docs.append(doc)
for doc in docs:
    status, _ = request_json(f"{URL}/{INDEX}/_create/{doc['event_id']}", "audit_ingest", "TEST-audit_ingest_password", "PUT", doc)
    assert status == 201, status
assert request_json(f"{URL}/{INDEX}/_refresh", "elastic", "TEST-audit_elastic_password", "POST")[0] == 200
policies = [ClientPolicy(basic, plans.BASIC, None, None), ClientPolicy(pro, plans.PROFESSIONAL, None, None),
            ClientPolicy(grace, plans.BASIC, 365, now + timedelta(days=10))]
engine = Engine(URL, "TEST-audit_retention_password")
first = purge(engine, policies, now)
assert request_json(f"{URL}/{INDEX}/_refresh", "elastic", "TEST-audit_elastic_password", "POST")[0] == 200
second = purge(engine, policies, now)  # Idempotente: una segunda ejecución no borra más.
assert request_json(f"{URL}/{INDEX}/_refresh", "elastic", "TEST-audit_elastic_password", "POST")[0] == 200
def remaining(client):
    query = {"bool": {"filter": [{"term": {"client_id": str(client)}}]}} if client else {"bool": {"must_not": [{"exists": {"field": "client_id"}}]}}
    return request_json(f"{URL}/{INDEX}/_count", "elastic", "TEST-audit_elastic_password", "POST", {"query": query})[1]["count"]
print(json.dumps({
    "deleted_first": {("global" if r.client_id is None else {basic: "basic", pro: "pro", grace: "grace"}[r.client_id]): r.deleted for r in first},
    "deleted_second": sum(r.deleted for r in second),
    "remaining": {"basic": remaining(basic), "pro": remaining(pro), "grace": remaining(grace), "global": remaining(None)},
}))
