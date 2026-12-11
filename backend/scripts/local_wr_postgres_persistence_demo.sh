#!/usr/bin/env bash
# Local disposable PostgreSQL restart-persistence demonstration for Work & Revenue.
# Uses Docker only. No paid cloud services. Not a production or staging claim.
set -euo pipefail

NAME="${WR_PG_DEMO_NAME:-wr-pg-persist-demo}"
VOLUME="${WR_PG_DEMO_VOLUME:-wr-pg-persist-demo-data}"
IMAGE="${WR_PG_DEMO_IMAGE:-postgres:16-alpine}"
PORT="${WR_PG_DEMO_PORT:-55432}"
DB="${WR_PG_DEMO_DB:-wr_persist_demo}"
USER_NAME="${WR_PG_DEMO_USER:-wr_demo}"
PASSWORD="${WR_PG_DEMO_PASSWORD:-wr_demo_local_only}"
MARKER_ID="${WR_PG_DEMO_MARKER:-WR-DEMO-MARKER-001}"

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required for the local disposable demo" >&2
  exit 1
fi

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
}
if [[ "${WR_PG_DEMO_KEEP:-0}" != "1" ]]; then
  trap cleanup EXIT
fi

echo "== Work & Revenue local PostgreSQL persistence demo =="
echo "container=$NAME volume=$VOLUME port=$PORT (disposable; not production)"

docker volume create "$VOLUME" >/dev/null
cleanup
docker run -d --name "$NAME" \
  -e POSTGRES_DB="$DB" \
  -e POSTGRES_USER="$USER_NAME" \
  -e POSTGRES_PASSWORD="$PASSWORD" \
  -p "127.0.0.1:${PORT}:5432" \
  -v "${VOLUME}:/var/lib/postgresql/data" \
  "$IMAGE" >/dev/null

echo "Waiting for PostgreSQL readiness..."
for _ in $(seq 1 40); do
  if docker exec "$NAME" pg_isready -U "$USER_NAME" -d "$DB" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done
docker exec "$NAME" pg_isready -U "$USER_NAME" -d "$DB" >/dev/null

docker exec -i "$NAME" psql -U "$USER_NAME" -d "$DB" <<SQL
CREATE TABLE IF NOT EXISTS wr_scheduler_demo (
  marker_id text PRIMARY KEY,
  note text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO wr_scheduler_demo (marker_id, note)
VALUES ('${MARKER_ID}', 'pre-restart owner-scoped scheduler evidence marker')
ON CONFLICT (marker_id) DO UPDATE
  SET note = EXCLUDED.note,
      recorded_at = now();
SQL

echo "Marker written. Restarting container to prove volume persistence..."
docker restart "$NAME" >/dev/null

for _ in $(seq 1 40); do
  if docker exec "$NAME" pg_isready -U "$USER_NAME" -d "$DB" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

FOUND="$(docker exec -i "$NAME" psql -U "$USER_NAME" -d "$DB" -Atc \
  "SELECT marker_id || ' | ' || note FROM wr_scheduler_demo WHERE marker_id = '${MARKER_ID}';")"

if [[ -z "$FOUND" ]]; then
  echo "FAIL: marker missing after restart" >&2
  exit 2
fi

echo "PASS: persisted after restart -> $FOUND"
echo "This demonstrates local disposable volume persistence only."
echo "It does not verify hosted Render disks, paid Postgres, cron, or production readiness."
