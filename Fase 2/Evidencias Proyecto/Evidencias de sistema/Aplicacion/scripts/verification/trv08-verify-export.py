"""Verifica un archivo exportado por /api/audit/export: empresa única, firmas y ausencia de secretos.

Montar el NDJSON en /export.ndjson y las claves públicas en /keys. Ver guides/pruebas-trv08.md.
"""
import json, sys
from collections import Counter
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from app.audit import verify_event
keys = {p.stem: serialization.load_pem_public_key(p.read_bytes()) for p in Path("/keys").glob("*.pem")}
lines = Path("/export.ndjson").read_text(encoding="utf-8").splitlines()
clients, ok, bad, actions, streams = Counter(), 0, 0, Counter(), {}
gaps = 0
for line in lines:
    event = json.loads(line)
    clients[event.get("client_id")] += 1
    actions[event["action"]] += 1
    try:
        verify_event(json.loads(line), keys[event["integrity"]["key_id"]]); ok += 1
    except Exception:
        bad += 1
    seq = event["integrity"]["sequence"]; sid = event["integrity"]["stream_id"]
    streams.setdefault(sid, []).append(seq)
for seqs in streams.values():
    seqs.sort()
text = "\n".join(lines)
print(json.dumps({"eventos": len(lines), "empresas": dict(clients), "firmas_validas": ok, "firmas_invalidas": bad,
                  "desde": json.loads(lines[0])["occurred_at"], "hasta": json.loads(lines[-1])["occurred_at"],
                  "streams": len(streams), "acciones_top": actions.most_common(6),
                  "contiene_password_o_token": any(w in text.lower() for w in ("hashed_password", "access_token", "refresh_token", "\"password\":"))},
                 ensure_ascii=False, indent=1))
