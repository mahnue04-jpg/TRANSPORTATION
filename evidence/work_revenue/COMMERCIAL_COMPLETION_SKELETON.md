# Work & Revenue — Commercial Completion Skeleton

Honest evidence packaging only. Leave placeholders blank until verified artifacts
exist. Do **not** invent heartbeats, revenue, submissions, hosting claims, or
production readiness. This file is a template, not a completed release package.

Status for this package: **NOT PRODUCTION READY**

| Field | Value |
| --- | --- |
| Branch | `_fill: git branch_` |
| Head SHA | `_fill: git rev-parse HEAD_` |
| Date (UTC) | `_fill_` |
| Owner reviewer | `_fill_` |
| Production authorized | `no` |

---

## 1. Scope and non-claims
- In scope: `_fill_`
- Explicitly out of scope: `_fill_`
- Production / live money / live customer send claims: `none unless evidenced below`

## 2. Owner authentication and tenant isolation
- Evidence refs: `_fill: test names / screenshots / API samples_`
- Cross-tenant denial verified: `_yes/no + proof_`

## 3. Opportunity discovery (genuine sources only)
- Sources exercised: `_fill_`
- Discovered count (DB): `_fill or none_`
- Fabricated listings prohibited: `_yes/no + proof_`

## 4. Qualification outcomes
- Qualified count: `_fill or none_`
- Qualification rules / gates referenced: `_fill_`

## 5. Rejection / not-qualified handling
- Rejected / not-qualified count: `_fill or none_`
- Reasons preserved without invention: `_yes/no + proof_`

## 6. Pending applications
- Pending owner-review applications: `_fill or none_`
- APPROVED ≠ SUBMITTED verified: `_yes/no + proof_`

## 7. Submissions ledger
- Owner-recorded submissions: `_fill or none_`
- External send channel connected: `_yes/no_`
- Actual external sends: `_fill; default 0_`

## 8. Scheduler heartbeat (database evidence only)
- `last_heartbeat_at`: `_fill or none_`
- `heartbeat_source`: `_fill: scheduler_job_ledger / execution_ledger / none_`
- Owner dashboard refresh invents heartbeat: **must remain false**
- Proof: `_fill: test_nova_work_dashboard_heartbeat_honesty.py / API dump_`

## 9. Last execution record
- Job / period / status / timestamps: `_fill or none_`
- Source table / ledger: `_fill_`

## 10. Next execution record
- Due-at from persisted row only: `_fill or none_`
- Invented next-run on refresh: **prohibited**

## 11. Failures and attention states
- Failure count: `_fill or 0_`
- Recent failure periods: `_fill or none_`
- Operator action required: `_fill_`

## 12. Estimated pipeline revenue
- Amount: `_fill or 0_`
- Source: AMICOR estimated ledger only
- Not treated as cash: `_confirmed_`

## 13. Awarded / contracted revenue
- Amount: `_fill or 0_`
- Source: AMICOR contracted / awarded ledger
- Kept separate from estimated and collected: `_confirmed_`

## 14. Collected / owner-confirmed received revenue
- Amount: `_fill or 0_`
- Owner confirmation evidence: `_fill or none_`
- Processor / Stripe settlement proof: `_fill or absent_`

## 15. Revenue separation integrity
- Estimated ≠ awarded ≠ collected proven in UI/API: `_yes/no + proof_`
- Double-count check: `_fill_`

## 16. Owner dashboard display (`/nova/work`)
- Dark navy professional layout preserved: `_yes/no + screenshot_`
- Mobile responsive layout preserved: `_yes/no + screenshot_`
- Enterprise evidence panel shows genuine fields when present: `_yes/no_`

## 17. Central / intelligence surface integration (if present)
- Surfaces touched: `_fill or none on this branch_`
- Growth commercial pages unchanged: `_confirmed_`
- Delivery ops surfaces unchanged: `_confirmed_`

## 18. Local disposable PostgreSQL restart-persistence demo
- Script / doc used: `backend/scripts/local_wr_postgres_persistence_demo.sh` / `docs/work_revenue/LOCAL_POSTGRES_PERSISTENCE_DEMO.md`
- Demo run log / marker IDs: `_fill or not run_`
- Persistence after container restart verified: `_yes/no_`
- Paid cloud services used: `no (local disposable only)`

## 19. Automated regression evidence
- Heartbeat honesty tests: `_fill: pass/fail + command_`
- Work & Revenue regression subset: `_fill_`
- CI run URLs: `_fill or local-only_`

## 20. Safety gates still closed
- External submission enabled: `_default false_`
- Financial execution enabled: `_default false_`
- Stripe LIVE / real-money keys: `_absent_`
- Dispatch authorized from owner refresh: `false`

## 21. Remaining blockers
1. `_fill_`
2. `_fill_`
3. `_fill_`

## 22. Explicit non-readiness statement
- Production ready: **NO**
- Hosting / cron / paid autopilot verified: `_no unless separate evidence_`
- Owner approval still required before merge/deploy/live discovery/live send/charges: `_yes_`

---

### Attachment index
| # | Artifact path | Notes |
| --- | --- | --- |
| A1 | `_fill_` | `_fill_` |
| A2 | `_fill_` | `_fill_` |
