# Nova Work & Revenue — Commercial Consolidation Package

Branch: `cursor/nova-work-revenue-commercial-f277`  
Base: `feature/work-revenue-isolated-preflight-20261205` (PR #628 tip)

## What this package adds

1. **Global discovery adapters** (`work_revenue/discovery/`)
   - SAM.gov, Minnesota SWIFT/public gate, World Bank + UNGM gate, commercial buyer RFP feed, Remotive contractor boards
   - Fail-closed statuses: OK / NO_RESULTS / SOURCE_UNAVAILABLE / AUTH_REQUIRED / RATE_LIMITED / INVALID
2. **Commercial qualification layer**
   - Classes: Qualified, Conditionally qualified, Subcontract opportunity, Owner action required, Insufficient evidence, Disqualified, Expired, Duplicate, Suspicious or unverifiable
   - 0–10 scoring + profit protection estimates (estimate-only; no purchase authorization)
3. **Proposal / submission / handoff / fulfillment**
   - Honesty-first proposals from verified owner facts
   - Evidence-gated submission states
   - Cross-agent handoff contracts (Growth, Operations, Creative Studio, Central Intelligence, VoiceLedger export-only)
   - Post-award fulfillment scaffolding
4. **Commercial ops helper** — discover → qualify → prepare drafts (never auto-submit)
5. **Evidence** — `evidence/work_revenue/`

## Safety invariants

- No fabricated opportunities, qualifications, submissions, or revenue
- No uncontrolled outreach
- No application fees
- Dashboard refresh never fabricates scheduler heartbeats
- Live financial execution remains off

## Local verification

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export PYTHONPATH=.
pytest tests/test_nova_work_discovery_sources.py \
       tests/test_nova_work_scoring_profit.py \
       tests/test_nova_work_scheduler_heartbeat_honesty.py \
       tests/test_nova_work_revenue_proposals_handoffs.py -q
python scripts/nova_work_postgres_persistence_evidence.py
```

## Production readiness

Not production ready until owner completes the consolidated actions in
`evidence/work_revenue/COMMERCIAL_COMPLETION_REPORT.md` §21.
