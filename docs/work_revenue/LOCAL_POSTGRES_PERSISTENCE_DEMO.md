# Local disposable PostgreSQL restart-persistence demo

Local Docker-only demonstration that a Work & Revenue-style scheduler marker
survives a container restart when stored on a named volume.

This is **not**:

- hosted Render / paid Postgres proof
- production readiness
- a claim that autopilot cron is deployed
- permission to connect to customer databases

## Prerequisites

- Docker available on the machine running the demo
- No cloud credentials required

## Run

```bash
chmod +x backend/scripts/local_wr_postgres_persistence_demo.sh
./backend/scripts/local_wr_postgres_persistence_demo.sh
```

Optional environment overrides:

| Variable | Default | Purpose |
| --- | --- | --- |
| `WR_PG_DEMO_NAME` | `wr-pg-persist-demo` | Container name |
| `WR_PG_DEMO_VOLUME` | `wr-pg-persist-demo-data` | Named Docker volume |
| `WR_PG_DEMO_PORT` | `55432` | Localhost publish port |
| `WR_PG_DEMO_KEEP` | `0` | Set `1` to leave container running |

## Expected honest result

Script prints `PASS: persisted after restart` with the marker id when the
volume retained the row. That proves **local disposable** restart persistence
only. Record the command output under commercial completion section 18 if used
as evidence.

## Cleanup

```bash
docker rm -f wr-pg-persist-demo
docker volume rm wr-pg-persist-demo-data
```
