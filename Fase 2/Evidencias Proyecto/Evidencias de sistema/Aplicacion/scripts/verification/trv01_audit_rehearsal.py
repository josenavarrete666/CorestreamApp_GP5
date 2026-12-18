"""Coexistencia v1/v2: spool firmado -> collector real -> Elasticsearch efímero."""

import json
import os
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import audit
from scripts import audit_admin, audit_collector

WORK, URL, PASSWORD = Path("/tmp/work"), "http://127.0.0.1:9200", os.environ["RUN_PASS"]
SECRETS = WORK / "secrets"
SECRETS.mkdir()
for name in ("audit_elastic_password", "audit_kibana_password", "audit_ingest_password", "audit_reader_password"):
    (SECRETS / name).write_text(PASSWORD if name == "audit_elastic_password" else "synthetic-" + uuid4().hex)
os.environ.update(AUDIT_SEARCH_URL=URL, AUDIT_SECRETS_DIR=str(SECRETS))
key = Ed25519PrivateKey.generate()
key_file, public_dir, spool = WORK / "k.pem", WORK / "public", WORK / "spool"
key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
public_dir.mkdir()


def search(query):
    status, body = audit_collector.request_json(f"{URL}/{audit_collector.INDEX}/_refresh", "elastic", PASSWORD, "POST")
    assert status == 200, status
    status, body = audit_collector.request_json(f"{URL}/{audit_collector.INDEX}/_search", "elastic", PASSWORD, "POST",
                                                {"query": query, "size": 50})
    assert status == 200, status
    return [hit["_source"] for hit in body["hits"]["hits"]]


# Índice previo tal como lo creó TRV-07, sin campos empresariales.
status, _ = audit_collector.request_json(f"{URL}/{audit_collector.INDEX}", "elastic", PASSWORD, "PUT", {
    "mappings": {"dynamic": "strict", "properties": {
        "schema_version": {"type": "integer"}, "event_id": {"type": "keyword"}, "occurred_at": {"type": "date"},
        "kind": {"type": "keyword"}, "action": {"type": "keyword"}, "outcome": {"type": "keyword"},
        "request_id": {"type": "keyword"}, "actor": {"properties": {n: {"type": "keyword"} for n in ("type", "id", "role", "verification")}},
        "source": {"properties": {"ip": {"type": "keyword"}, "user_agent": {"type": "keyword"}}},
        "http": {"properties": {"method": {"type": "keyword"}, "route": {"type": "keyword"}, "status": {"type": "integer"}}},
        "resource": {"properties": {"type": {"type": "keyword"}, "id": {"type": "keyword"}}}, "details": {"type": "flattened"},
        "integrity": {"properties": {**{n: {"type": "keyword"} for n in ("algorithm", "key_id", "stream_id", "previous_hash", "payload_sha256", "signature")}, "sequence": {"type": "long"}}},
    }}})
assert status == 200, status

audit.configure_audit(str(spool), str(key_file), True)
(public_dir / f"{audit._writer.key_id}.pem").write_bytes(key.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
audit.emit("rehearsal.v1", "success")
ingest = audit_collector.Collector(spool, WORK / "state" / "offsets.sqlite3", public_dir, URL, PASSWORD)
ingest.password = PASSWORD
# El collector usa audit_ingest; en este ensayo el motor no aprovisiona aún esa cuenta.
original = audit_collector.request_json
audit_collector.request_json = lambda url, user, password, *a, **k: original(url, "elastic", PASSWORD, *a, **k)
assert ingest.collect_once() == 1
v1_before = search({"term": {"action": "rehearsal.v1"}})[0]

# Sin ampliar el mapping, un evento v2 bloquea sin avanzar: por eso va primero.
client_id = str(uuid4())
audit.configure_audit(str(spool), str(key_file), True, schema_version=2)
with audit.system_context("rehearsal", client_id=client_id):
    audit.emit("rehearsal.v2", "success")
try:
    ingest.collect_once()
    raise SystemExit("El mapping estricto debía rechazar v2")
except RuntimeError as exc:
    assert str(exc) == "audit.index_status_400", exc
position_blocked = ingest.db.execute("SELECT sum(position) FROM offsets").fetchone()[0]

audit_collector.request_json = original
audit_admin.provision()
audit_admin.provision()  # Idempotente.
audit_collector.request_json = lambda url, user, password, *a, **k: original(url, "elastic", PASSWORD, *a, **k)
assert ingest.collect_once() == 1
assert ingest.db.execute("SELECT sum(position) FROM offsets").fetchone()[0] > position_blocked
assert search({"term": {"action": "rehearsal.v1"}})[0] == v1_before
v2 = search({"term": {"client_id": client_id}})
assert len(v2) == 1 and v2[0]["schema_version"] == 2
audit.verify_event(v2[0], key.public_key())
audit.verify_event(v1_before, key.public_key())
print(json.dumps({"event": "trv01.audit_rehearsal", "v1_intact_and_verified": True, "v2_indexed_and_verified": True,
                  "strict_rejection_without_mapping": True, "provision_idempotent": True}))
