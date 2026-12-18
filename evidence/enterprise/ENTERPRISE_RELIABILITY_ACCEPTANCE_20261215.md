# AMICOR Enterprise reliability acceptance — 2026-12-15 (America/Chicago)

**Verdict: NO-GO for 24/7 availability.** Two+ distinct-period `WR_HQ_EVIDENCE_ACCEPTED` events are now **owner-verified** (five matched sender/receiver pairs on 2026-12-17). Dashboard connection flags remain false; commerce/free-tier blockers remain. Do not declare production 24/7 or enable external submission.

## What was compared

| Ref | Commit | Role |
|---|---|---|
| Prior deployed WR tip (stated) | `5618210ba3f16aec24666d670d5ba127db8c0af5` | Signed HQ evidence publisher; 15s timeout; hardcoded staging URL |
| WR commercial after #702 | `b8806af20748cac034128dc8dce3800e0c9a6fbb` | 60s timeout + bounded retry (429 / ConnectionRefused only) |
| WR commercial after #704 merge | `d237e1562297e85f0d017f4db11fa350100807d3` | Env allowlisted destination, outbox, retries 429/502-504/timeouts |
| Publisher tip | `8be83102db97878b0a05315a4177b559326f301c` | `hq_evidence_bridge.py` |
| Staging receiver #13 merge | `5f5d52db05659e9e8c0051d39a27107746e718db` | Explicit `duplicate:true` accepts |
| Receiver tip | `de126c238bae713978cb4a8e34b42a8be58815fa` | Idempotent period+payload recording |
| Live HQ package pin (build.sh) | `5ef22c5f2e5f18774ac58afe3a153094aa6bfb0c` | Growth S2S package; not SAM soft-fail `7320141b` |
| Soft-fail undeployed tip | `7320141b4e42300d26d36691353fc5da239d3029` | Enterprise master; `unified-command` still 404 live |

## Required actions status

1. Inspected WR branch `cursor/nova-work-revenue-commercial-f277` — done.
2. Compared to deployed `5618210b` — done (diff was cold-start then outbox harden).
3. Validated 60s timeout + bounded retry — present in `8be83102` / merged tip; CI green on #704.
4. Hardcoded staging URL removed — destination from `NOVA_WORK_REVENUE_EVIDENCE_URL` or `NOVA_ENTERPRISE_API_BASE` with HTTPS host allowlist; fails closed if unset.
5. Durable outbox + receiver duplicate prevention — publisher outbox (cap 24) merged; staging receiver duplicate harden merged.
6. Enterprise hosting interruptions — free-tier cold start still applies; no paid always-on without owner spend approval. Live `/healthz` recovered after wake.
7. Commerce scheduler — root cause is stacked owner config/deploy, not a silent code poison: live HQ lacks SAM soft-fail tip; commerce Postgres/flags/cron not proven. Soft-fail code exists undeployed on enterprise-master.
8. Regression tests — staging receiver **5 passed**; UID overlay validate **54 passed**; TRANSPORTATION #704 CI (staging-autopilot-dry-run, qualification-regression, backend-diagnostic, work-revenue-diagnostic) **SUCCESS**. Local bridge allowlist/timeout invariants asserted.
9. Deploy through Render — **blocked**: no `RENDER_API_KEY` in this environment; both services use Manual Deploy (auto-deploy off). Merges completed; Manual Deploy still required.
10. Consecutive autonomous HQ accepts — **owner-verified 2026-12-17**: five matched `WR_HQ_EVIDENCE_ACCEPTED` / HTTP 200 POSTs on cron `crn-dca5uqek1f9s738t13p0` ↔ HQ `srv-dbuvlccipgvc73d316ug` (sender tip `d237e156`). See reconciliation section.

## Live probes (America/Chicago 2026-12-15 23:30:56 CST; UTC 2026-12-16T05:30:56Z)

| Surface | Result |
|---|---|
| HQ staging `/healthz` | HTTP 200 `environment=staging synthetic_only=true` |
| HQ `POST .../work-revenue-evidence` (no sig) | HTTP 403 Evidence signature required |
| HQ `POST .../unified-command` | HTTP 404 (soft-fail/enterprise-master tip not live) |
| Health ISF `/api/health/live` | HTTP 200; deploy_commit `90c75a4251867cc9ca4dd61118e43c04782bd5ca` (old Creative Studio restore branch) |
| Growth auth-metadata | HTTP 200; ops_report_present=true; received_at=`2026-12-16T05:15:49.307985+00:00`; genuine_prospects=8; followups_queued=8 |
| Growth self-check | ok=true; connected/operations_linked/bidirectional=true |
| Growth schedules/cron | HTTP 503 `growth_machine_access_required` (no tick executed) |
| VoiceLedger staging shell | HTTP 200 |
| Creative Studio shell on Health ISF | HTTP 200 |

## Agent connectivity (honest)

| Agent | Status |
|---|---|
| Growth → Enterprise S2S | Connected; ops report present; outreach not authorized |
| Work & Revenue → HQ evidence | Sender `d237e156` LIVE; five matched accepts owner-verified 2026-12-17; GET still owner-auth gated; dashboard flags false |
| Operations | Health ISF live OK; no new fulfillment claims |
| Creative Studio | Shell HTTP 200; no new Studio feature work this session |
| VoiceLedger | Staging shell HTTP 200 |
| Commerce scheduler | Not green live; needs soft-fail pin deploy + Postgres + flags + dedicated cron |

## Customer activity / revenue (no fabrication)

- Growth ops echo: **8** genuine_prospects, **8** followups_queued (count-only; not proof of paying customers).
- Enterprise auth-metadata: `stripe_live_authorized=false` at enterprise grant layer; ops echo reports `stripe_live_authorized=true` from Growth snapshot — treat as **unverified for revenue** until owner-authorized live settlement evidence is reviewed.
- **Verified revenue this session: none claimed.**
- Unauthorized outreach/charges: not performed.

## Owner blockers before any 24/7 claim

1. Add Cloud Agent / operator `RENDER_API_KEY` **or** Manual Deploy:
   - WR cron `crn-dca5uqek1f9s738t13p0` → tip including `d237e156` / `8be83102`
   - HQ web `srv-dbuvlccipgvc73d316ug` → tip including `5f5d52d` / `de126c2`
2. On WR cron set `NOVA_WORK_REVENUE_EVIDENCE_URL` or `NOVA_ENTERPRISE_API_BASE` (plus existing bridge flag + HMAC key). Without destination env, bridge fails closed.
3. Prove **two** distinct-period `WR_HQ_EVIDENCE_ACCEPTED` — **MET** (five owner-correlated events 2026-12-17). Remaining: authenticated dashboard visibility / connection flags.
4. Commerce: Manual Deploy soft-fail package (`7320141b` / staging pin PR #2 is CONFLICTING), provision existing commerce Postgres + required flags, attach a real commerce cron (not the WR cron).
5. Free-tier spin-down prevents true 24/7 without owner-approved paid always-on (spending restriction).

## Rollback

- WR: previous tip `5618210b` / pre-#704 `b8806af2`
- Staging overlay: pre-#13 `2401eb5`; Render rollback baseline noted in overlay `build.sh` (`a5090d16` / `dep-dc31sggn74is73e4bvi0`)


## Recheck — 2026-12-16 04:41 CST (timer)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST .../work-revenue-evidence` now returns **422** (`query.request`) instead of 403; Render logs still unreadable without `RENDER_API_KEY`. #705 pending / #706 draft unchanged. Detail: `evidence/enterprise/WR_HQ_EVIDENCE_ACCEPT_RECHECK_20261216.md`.


## Recheck — 2026-12-16 06:44 CST (timer #2)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST .../work-revenue-evidence` still **422** (`query.request`); GET 401; Render logs unavailable without `RENDER_API_KEY`. Growth ops echo `ops_report_present=false`. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261216T1244Z.json`.

## Recheck — 2026-12-16 08:47 CST (timer #3)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST .../work-revenue-evidence` still **422**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261216T1444Z.json`.

## Recheck — 2026-12-16 10:49 CST (timer #4)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST .../work-revenue-evidence` still **422**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261216T1647Z.json`.

## Recheck — 2026-12-16 12:52 CST (timer #5)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST .../work-revenue-evidence` still **422**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261216T1849Z.json`.

## Recheck — 2026-12-16 14:55 CST (timer #6)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST .../work-revenue-evidence` still **422**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261216T2052Z.json`.

## Recheck — 2026-12-16 16:57 CST (timer #7)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified (Render logs unavailable; GET 401). **Material change:** HQ `POST .../work-revenue-evidence` now returns **403** `Evidence signature required` / invalid (was **422** on timers #1–#6) — bridge signature path healthy again. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261216T2255Z.json`.

## Recheck — 2026-12-16 19:00 CST (timer #8)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST` remains healthy **403** signature required/invalid; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261217T0057Z.json`.

## Recheck — 2026-12-16 21:03 CST (timer #9)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST` remains healthy **403**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261217T0300Z.json`.

## Recheck — 2026-12-16 23:05 CST (timer #10)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST` remains healthy **403**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261217T0503Z.json`.

## Recheck — 2026-12-17 01:08 CST (timer #11)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST` remains healthy **403**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261217T0706Z.json`.

## Recheck — 2026-12-17 03:10 CST (timer #12)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST` remains healthy **403**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261217T0908Z.json`.

## Recheck — 2026-12-17 05:13 CST (timer #13)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST` remains healthy **403**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261217T1110Z.json`.

## Recheck — 2026-12-17 07:15 CST (timer #14)

Still **no** two distinct-period `WR_HQ_EVIDENCE_ACCEPTED` verified. HQ `POST` remains healthy **403**; GET 401; `RENDER_API_KEY` missing. #705 pending / #706 draft unchanged. Artifact: `/opt/cursor/artifacts/WR_HQ_EVIDENCE_RECHECK/RECHECK_20261217T1313Z.json`.


## Reconciliation — 2026-12-17 08:32 CST (owner #705 comment)

Owner-authorized integration investigation recorded **five** matching `WR_HQ_EVIDENCE_ACCEPTED` / HTTP 200 POST events (UTC): `06:02:40`, `08:02:28`, `10:02:00`, `12:02:50`, `14:02:28` between sender cron `crn-dca5uqek1f9s738t13p0` (`d237e156`) and HQ `srv-dbuvlccipgvc73d316ug`.

**Recheck logic correction:** Prior agent timers reported “0 verified” because this environment lacks `RENDER_API_KEY` and unauthenticated GET returns 401. Those 401/403 probes are auth/signature gates — **not** proof of sender failure. Owner-correlated logs supersede the agent-only accept count for the two-period gate.

**Still open (no 24/7 claim):**
- Sender flags: `dashboard_connected_flag=false`, `enterprise_api_base_configured=false`, `live_dashboard_session_verified=false`
- Authenticated owner dashboard readback of stored evidence: not verified in-agent (GET 401 without owner session; workspace shell + evidence JS are present)
- SAM.gov HTTP 404 separate; #706 remains draft; no redeploy/spend/credential rotation

Detail: `evidence/enterprise/WR_HQ_EVIDENCE_ACCEPT_RECONCILED_20261217.md`
