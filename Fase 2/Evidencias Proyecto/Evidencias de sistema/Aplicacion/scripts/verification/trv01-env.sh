#!/usr/bin/env bash
# Entorno efímero TRV-01: PostgreSQL tmpfs y Redis propios, sin puertos ni volúmenes
# de la instalación. Solo retira los contenedores creados con su UUID.
#   trv01-env.sh up | test <comando...> | down | status
# Desde PowerShell, en la raíz:
#   wsl -d Ubuntu-24.04 -u root --cd "$PWD" --exec /bin/bash scripts/verification/trv01-env.sh up
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STATE=/tmp/corestream-trv01-run
IMAGE="${TRV01_IMAGE:-corestream-docker-backend:dev}"
OUT="$ROOT/.verification/trv01"

load() { [ -s "$STATE" ] || { echo "Sin entorno activo: ejecutar up" >&2; exit 2; }; RUN="$(cat "$STATE")"; PG="corestream-trv01-pg-$RUN"; REDIS="corestream-trv01-redis-$RUN"; }

case "${1:-}" in
  up)
    [ -s "$STATE" ] && { echo "Ya existe un entorno: $(cat "$STATE")" >&2; exit 2; }
    RUN="$(cat /proc/sys/kernel/random/uuid)"; PG="corestream-trv01-pg-$RUN"; REDIS="corestream-trv01-redis-$RUN"
    docker run --detach --rm --name "$PG" --network none --tmpfs /var/lib/postgresql/data:rw,size=536870912 \
      -e POSTGRES_HOST_AUTH_METHOD=trust postgres:15 >/dev/null || exit 1
    echo "$RUN" > "$STATE"
    for _ in $(seq 1 60); do docker exec "$PG" pg_isready -U postgres -h 127.0.0.1 >/dev/null 2>&1 && break; sleep 1; done
    sleep 2
    docker exec "$PG" createdb -U postgres corestream_test || exit 1
    docker exec "$PG" psql -q -U postgres -d corestream_test -v ON_ERROR_STOP=1 \
      -c "CREATE SCHEMA trv01_guard; CREATE TABLE trv01_guard.owner (run_id text NOT NULL); INSERT INTO trv01_guard.owner VALUES ('$RUN');" || exit 1
    docker run --detach --rm --name "$REDIS" --network "container:$PG" redis:7 redis-server --save "" --appendonly no --bind 127.0.0.1 >/dev/null || exit 1
    sleep 1; docker exec "$REDIS" redis-cli PING
    mkdir -p "$OUT"; echo "RUN=$RUN"
    ;;
  test)
    load; shift
    DB=postgresql+asyncpg://postgres@127.0.0.1:5432/corestream_test
    # Una suite legacy puede recrear la base y perder el marcador: reponerlo solo en PG propio.
    docker exec "$PG" psql -q -U postgres -d corestream_test -v ON_ERROR_STOP=1 \
      -c "CREATE SCHEMA IF NOT EXISTS trv01_guard; CREATE TABLE IF NOT EXISTS trv01_guard.owner (run_id text NOT NULL); INSERT INTO trv01_guard.owner SELECT '$RUN' WHERE NOT EXISTS (SELECT 1 FROM trv01_guard.owner);" >/dev/null || exit 1
    docker run --rm --network "container:$PG" \
      -v "$ROOT/backend/app:/app/app:ro" -v "$ROOT/backend/tests:/app/tests:ro" -v "$ROOT/backend/alembic:/app/alembic:ro" \
      -v "$ROOT/backend/scripts:/app/scripts:ro" -v "$ROOT/backend/alembic.ini:/app/alembic.ini:ro" \
      -v "$ROOT/backend/alembic-trv01.ini:/app/alembic-trv01.ini:ro" -v "$ROOT/backend/pyproject.toml:/app/pyproject.toml:ro" \
      -v "$OUT:/verification" --tmpfs /tmp/trv01-storage:rw,uid=1000,mode=0700 \
      -e DATABASE_URL="$DB" -e TEST_DATABASE_URL="$DB" -e TRV01_RUN_ID="$RUN" -e SECRET_KEY=synthetic-trv01-tests-only \
      -e ENVIRONMENT=test -e SQL_ECHO=false -e FIREBASE_CREDENTIALS_FILE= -e STORAGE_BACKEND=local -e UPLOAD_DIR=/tmp/trv01-storage \
      -e REDIS_URL=redis://127.0.0.1:6379/15 -e TEST_REDIS_URL=redis://127.0.0.1:6379/15 -e PYTHONDONTWRITEBYTECODE=1 \
      -e TRV01_SCHEMA_TESTS="${TRV01_SCHEMA_TESTS:-1}" -e TRV01_CONTEXT_TESTS="${TRV01_CONTEXT_TESTS:-1}" \
      "$IMAGE" "$@"
    ;;
  down)
    load
    docker rm -f "$REDIS" "$PG" >/dev/null; rm -f "$STATE"; echo "Retirado $RUN"
    ;;
  status)
    docker ps --filter name=corestream-trv01- --format '{{.Names}} {{.Status}}'
    ;;
  *) echo "Uso: $0 up|test <comando>|down|status" >&2; exit 2 ;;
esac
