#!/usr/bin/env bash
# Ensayo del despliegue TRV-01 en un proyecto Compose propio, con datos sintéticos.
# Nunca toca el proyecto corestream-docker, sus volúmenes, ni la base real.
#   trv01-rehearsal.sh up-legacy | migrate | bootstrap | status | psql <sql> | remove
# Requiere mantener activa la distribución WSL (una sesión abierta) durante el ensayo.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROJECT=corestream-trv01-rehearsal
ENVF=/tmp/trv01-rehearsal.env
OUT="$ROOT/.verification/trv01"
INITIAL_ID=7c1f6d9e-52f4-4f7e-9d44-3a1a0c0b7e11
legacy() { docker compose -p "$PROJECT" --env-file "$ENVF" -f "$ROOT/docker-compose.yml" "$@"; }
multi() { docker compose -p "$PROJECT" --env-file "$ENVF" -f "$ROOT/docker-compose.yml" -f "$ROOT/docker-compose.trv01.yml" "$@"; }
pg() { legacy exec -T postgres "$@"; }
wait_healthy() {
  for _ in $(seq 1 90); do
    state="$(docker inspect -f '{{.State.Health.Status}}' "${PROJECT}-backend-1" 2>/dev/null || true)"
    [ "$state" = healthy ] && return 0; sleep 2
  done
  echo "Backend no saludable" >&2; docker logs --tail 30 "${PROJECT}-backend-1" >&2; return 1
}
counts() { pg psql -At -U corestream -d "$1" -c "SELECT string_agg(t || '=' || c, ',' ORDER BY t) FROM (SELECT 'users' t, count(*) c FROM users UNION ALL SELECT 'applications', count(*) FROM applications UNION ALL SELECT 'epics', count(*) FROM epics UNION ALL SELECT 'tickets', count(*) FROM tickets UNION ALL SELECT 'documents', count(*) FROM documents UNION ALL SELECT 'notifications', count(*) FROM notifications) q"; }
hashes() { pg psql -At -U corestream -d "$1" -c "SELECT md5(string_agg(id::text || hashed_password, ',' ORDER BY id)) FROM users"; }

case "${1:-}" in
  up-legacy)
    [ -e "$ENVF" ] && { echo "Ensayo ya preparado" >&2; exit 2; }
    umask 077; mkdir -p "$OUT"
    PW="Synthetic-$(head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n')!"
    cat > "$ENVF" <<EOF
POSTGRES_PASSWORD=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
SECRET_KEY=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
BACKEND_PORT=8091
POSTGRES_PORT=5533
REDIS_PORT=6480
FIREBASE_CREDENTIALS_FILE=${TRV01_FIREBASE_FILE:-}
TRV01_INITIAL_CLIENT_ID=$INITIAL_ID
TRV01_INITIAL_CLIENT_CODE=empresa-inicial-ensayo
TRV01_INITIAL_CLIENT_NAME=Empresa inicial de ensayo
EOF
    printf '{"admin_email":"legacy-admin@example.com","admin_password":"%s","initial_client_id":"%s"}\n' "$PW" "$INITIAL_ID" > "$OUT/rehearsal.json"
    legacy up -d --no-build --wait postgres redis
    legacy run --rm --no-deps migrate
    legacy run --rm --no-deps backend python -m app.scripts.create_admin --email legacy-admin@example.com --full-name "Legacy Admin" --password "$PW"
    legacy up -d --no-build --no-deps backend
    wait_healthy; pg psql -At -U corestream -d corestream -c "SELECT version_num FROM alembic_version"
    ;;
  migrate)
    legacy stop backend
    pg pg_dump -U corestream -d corestream --format=custom --file=/tmp/trv01-before.dump
    pg createdb -U corestream trv01_restore_check
    pg pg_restore -U corestream -d trv01_restore_check --exit-on-error /tmp/trv01-before.dump
    before="$(counts corestream)"; restored="$(counts trv01_restore_check)"
    [ "$before" = "$restored" ] || { echo "Restore distinto: $before / $restored" >&2; exit 1; }
    credentials="$(hashes corestream)"
    # Sin empresa inicial, una base con datos debe abortar antes de cambiar nada.
    grep -v '^TRV01_INITIAL' "$ENVF" > /tmp/trv01-rehearsal-noinitial.env
    if docker compose -p "$PROJECT" --env-file /tmp/trv01-rehearsal-noinitial.env -f "$ROOT/docker-compose.yml" -f "$ROOT/docker-compose.trv01.yml" run --rm --no-deps migrate >/tmp/trv01-abort.log 2>&1; then
      echo "La migración debía abortar sin empresa inicial" >&2; exit 1
    fi
    grep -q "se requiere empresa inicial" /tmp/trv01-abort.log || { echo "Abortó por otra causa" >&2; tail -5 /tmp/trv01-abort.log >&2; exit 1; }
    pg psql -At -U corestream -d corestream -c "SELECT version_num FROM alembic_version" | grep -qx k7l8m9n0o1p2
    multi run --rm --no-deps migrate
    [ "$(counts corestream)" = "$before" ] || { echo "Recuentos alterados" >&2; exit 1; }
    [ "$(hashes corestream)" = "$credentials" ] || { echo "Credenciales alteradas" >&2; exit 1; }
    multi up -d --no-build --no-deps backend
    wait_healthy
    printf '{"restore_counts_equal":true,"abort_without_initial_client":true,"credentials_preserved":true,"counts":"%s","revision":"%s"}\n' \
      "$before" "$(pg psql -At -U corestream -d corestream -c 'SELECT version_num FROM alembic_version')" | tee "$OUT/migration-report.json"
    ;;
  bootstrap)
    PW="Operator-$(head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n')!"
    printf '%s' "$PW" > /tmp/trv01-op-pass; chmod 644 /tmp/trv01-op-pass
    multi run --rm --no-deps -v /tmp/trv01-op-pass:/tmp/op:ro backend python -m app.scripts.create_platform_operator --email operador@example.com --full-name "Operador de ensayo" --password-file /tmp/op
    multi run --rm --no-deps -v /tmp/trv01-op-pass:/tmp/op:ro backend python -m app.scripts.create_platform_operator --email operador@example.com --full-name "Otro" --password-file /tmp/op
    rm -f /tmp/trv01-op-pass
    python3 - "$OUT/rehearsal.json" "$PW" <<'PY'
import json, sys
path, password = sys.argv[1:]
data = json.load(open(path)); data.update(operator_email="operador@example.com", operator_password=password)
json.dump(data, open(path, "w"))
PY
    ;;
  psql) shift; pg psql -q -At -U corestream -d corestream -c "$1" ;;
  status) docker compose -p "$PROJECT" ps -a --format '{{.Service}} {{.State}}' 2>/dev/null || true ;;
  remove)
    # Sin "down -v": retira por nombre únicamente los recursos de este proyecto.
    ids="$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT")"
    [ -n "$ids" ] && docker rm -f $ids >/dev/null
    for volume in $(docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT"); do docker volume rm "$volume" >/dev/null; done
    for network in $(docker network ls -q --filter "label=com.docker.compose.project=$PROJECT"); do docker network rm "$network" >/dev/null; done
    rm -f "$ENVF"; echo "Ensayo retirado"
    ;;
  *) echo "Uso: $0 up-legacy|migrate|bootstrap|status|psql <sql>|remove" >&2; exit 2 ;;
esac
