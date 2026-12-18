#!/usr/bin/env bash
# Ensayo TRV-01 de auditoría contra Elasticsearch real efímero: índice v1 existente,
# ampliación aditiva y coexistencia v1/v2 con collector real. No usa la instalación.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="${TRV01_IMAGE:-corestream-docker-backend:dev}"
RUN="$(cat /proc/sys/kernel/random/uuid)"
ES="corestream-trv01-es-$RUN"
PASS="synthetic-$(echo "$RUN" | tr -d '-')"
trap 'docker rm -f "$ES" >/dev/null 2>&1 || true' EXIT
docker run --detach --rm --name "$ES" --network none --memory 1500m -e discovery.type=single-node \
  -e xpack.security.enabled=true -e xpack.security.http.ssl.enabled=false -e xpack.security.transport.ssl.enabled=false \
  -e xpack.ml.enabled=false -e node.store.allow_mmap=false -e ES_JAVA_OPTS="-Xms384m -Xmx384m" -e ELASTIC_PASSWORD="$PASS" \
  docker.elastic.co/elasticsearch/elasticsearch:9.5.6 >/dev/null
for _ in $(seq 1 90); do docker exec "$ES" curl -fsS -u "elastic:$PASS" http://127.0.0.1:9200/_cluster/health >/dev/null 2>&1 && break; sleep 2; done
docker run --rm --network "container:$ES" -e RUN_PASS="$PASS" \
  -v "$ROOT/backend/app:/app/app:ro" -v "$ROOT/backend/scripts:/app/scripts:ro" \
  -v "$ROOT/scripts/verification/trv01_audit_rehearsal.py:/tmp/rehearsal.py:ro" \
  --tmpfs /tmp/work:rw,uid=1000,mode=0700 -w /app -e PYTHONPATH=/app -e PYTHONDONTWRITEBYTECODE=1 \
  "$IMAGE" python /tmp/rehearsal.py
