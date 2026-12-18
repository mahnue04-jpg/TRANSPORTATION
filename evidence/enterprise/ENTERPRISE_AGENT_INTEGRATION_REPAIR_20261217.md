# AMICOR Enterprise agent integration repair — 2026-12-17

Branch: `cursor/enterprise-agent-integration-repair-b793` (from deployed WR tip `d237e156`).  
**No redeploy of** cron `crn-dca5uqek1f9s738t13p0` / HQ `srv-dbuvlccipgvc73d316ug` in this change — owner Manual Deploy required to pick up sender code.

## Root causes addressed

| Symptom | Root cause | Fix |
|---------|------------|-----|
| `enterprise_api_base_configured=false` while accepts succeed | Flag only checked `NOVA_ENTERPRISE_API_BASE`; live cron uses `NOVA_WORK_REVENUE_EVIDENCE_URL` | Destination resolution via `resolve_evidence_url()`; explicit URL/base fields |
| `dashboard_connected_flag=false` | Unimplemented stub in readback | Remains false until owner-attested session; not forced true from HMAC accepts |
| `live_dashboard_session_verified=false` | Hardcoded; cron has no owner session | Remains false by design; documented |
| 401/403 probes treated as sender failure | Recurring recheck logic | `enterprise_probe_classify.py` + regressions |
| SAM.gov HTTP 404 | Wrong host `api.sam.gov` (404); official is `sam.gov/api/prod/...` | URL corrected in both adapters; 404 classified non-retryable |

## Preserved

- Deployed WR `d237e156` / receiver tip (owner: `4f3eb58…`) — not redeployed here
- Five consecutive accepts 2026-12-17 (owner-correlated)
- Auth + HMAC signature requirements
- Growth bidirectional connectivity untouched
- External submission / Stripe LIVE / outreach remain off

## Changed files (this PR)

- `backend/app/core/nova/v3/hosted_cycle_evidence.py`
- `backend/app/core/nova/v3/enterprise_probe_classify.py` (new)
- `backend/app/core/nova/v3/multi_source_discovery.py`
- `backend/app/core/nova/work_revenue/discovery/sam_gov.py`
- `backend/scripts/nova_work_staging_readback.py`
- `backend/tests/test_nova_enterprise_probe_classify.py` (new)
- `backend/tests/test_nova_work_hosted_cycle_evidence.py`
- `backend/tests/test_nova_sam_gov_discovery.py`

## Tests run

`pytest` focused: `test_nova_enterprise_probe_classify`, `test_nova_work_hosted_cycle_evidence`, `test_sam_gov_api_url_uses_official_prod_host` — **12 passed**.

## Owner actions after merge

1. Manual Deploy WR cron to this tip (single deploy) — **do not** recreate services
2. Confirm next `WR_HOSTED_ACCEPTANCE_EVIDENCE_V1` shows `evidence_destination_resolved=true` / `connection_state=degraded|unverified`
3. Authenticated owner GET of HQ evidence for dashboard visibility (session proof)
4. SAM.gov: with existing `SAM_GOV_API_KEY`, confirm discovery no longer 404s on wrong host (no new paid API purchase)

## Follow-on in this branch (contract consolidation)

- `backend/app/core/nova/v3/enterprise_agent_report_contract.py` — shared `enterprise_agent_report_v1` shape, connection states, TEST/LIVE finance separation, legacy Growth/Creative normalize
- `backend/app/core/nova/v3/enterprise_agent_board.py` — seven-agent board; soft-isolate missing agents
- Owner routes: `GET /api/nova/work/enterprise/agent-board`, `POST .../heartbeat/{agent_id}`
- Tests: `test_nova_enterprise_agent_report_contract.py`, `test_nova_enterprise_agent_board.py`
- Commerce #706 review: `COMMERCE_706_TEST_LIVE_REVIEW_20261217.md`
- Matrix: `AGENT_CONNECTIVITY_MATRIX_20261217.md`
- Completion report: `ENTERPRISE_COMPLETION_REPORT_20261217.md`

## Still open (tracked separately)

- Creative Studio auth verify: PR #718 (completes #716 gap); live 401 + TestClient 200 done — owner merge/release
- Independent HQ push for Ops / Receptionist / Comms (board rows honest; push not fabricated)
- Wire main dashboard UI panels to contract validators
- 24h sustained reliability window before 24/7 claim
- Owner Manual Deploy of this tip for WR flag truthfulness in production cron lines
