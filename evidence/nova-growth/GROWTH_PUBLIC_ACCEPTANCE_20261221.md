# Nova Growth Agent — Post-Public production acceptance

America/Chicago — 2026-12-21 11:12–11:16 AM CT

## Visibility

| Item | Value |
| --- | --- |
| App | https://nova-growth-pilot.apps.grok.bot |
| Visibility | **Public** (`get-app-access`) |
| Live deploy marker | `b78a49cff5ed` |
| Health ISF | `deploy_commit=90c75a425186`, branch `fix/creative-studio-restore-page-20261031` |

## Timestamped probes (2026-12-21)

| Time (CT) | Check | Result |
| --- | --- | --- |
| 11:12:07 AM | Unauthenticated `GET /api/schedules/cron` | **HTTP 401 JSON** `{"error":"cron_unauthorized"}` (not sign-in HTML) |
| 11:12:07 AM | Wrong Bearer on cron | **HTTP 401 JSON** `cron_unauthorized` |
| 11:12:07 AM | Unauthenticated `GET /api/schedules/enterprise-sync` | **HTTP 401 JSON** `cron_unauthorized` |
| 11:12:07 AM | Webhook missing/invalid Stripe signature | **HTTP 400 JSON** `{"error":"invalid_signature"}` |
| 11:12:07 AM | `/api/dashboard`, `/api/version`, `/api/billing/live-readiness`, `/api/checkout`, `/api/enterprise/auth-status` | **HTTP 401 JSON** `unauthorized` / `missing_header` |
| 11:12:25 AM | Outreach, kill, discover, acceptance, commercial, subscription, fictional-lead correction | **HTTP 401** |
| 11:12:25 AM | Health ISF `POST /report` without service token | **HTTP 401** `service_token_required` |
| 11:12:25 AM | Public homepage + Next.js chunks | No secrets, no customer records, no lead emails |
| 11:12:07 AM | Enterprise self-check | HTTP 200; `connected`/`operations_linked`/`bidirectional` true; genuine **8**; `received_at` **11:00:55 AM CT**; runs **200** |
| 11:15:48 AM | Repeat cron + webhook | Still 401 JSON / 400 invalid_signature |
| 11:15:49 AM | Enterprise ops record | **New durable record** `received_at=2026-12-21T17:15:49.001811Z` (**11:15:49 AM CT**); genuine **8**; SHA `b78a49cff5ed`; flags remain true |

Prior record at 11:00:55 AM CT → next at 11:15:49 AM CT matches `vercel.json` schedule `*/15 * * * *`. No browser session was used.

## Acceptance matrix

| Requirement | Result |
| --- | --- |
| Unauthenticated cron returns 401 JSON | **PASS** |
| Authenticated scheduled execution without open browser | **PASS** — durable Enterprise `received_at` advanced 11:00:55 → 11:15:49 AM CT |
| Stripe webhook reachable; invalid signatures rejected | **PASS** |
| Owner/customer/admin/financial records protected | **PASS** |
| `connected` / `operations_linked` / `bidirectional` | **PASS** (all true after Public + after 11:15 tick) |
| Eight genuine prospects | **PASS** (`genuine_prospects:8`) |
| Four demo prospects | **PARTIAL** — public ISF echo still omits `demo_leads`. Taxonomy + regression still assert 8 genuine / 4 demo on this build (`commercial-ready.test.mjs`) |
| New durable ops record | **PASS** |
| No duplicate deployment / unauthorized commerce | **PASS** — single slug; outreach echo `false`; Enterprise LIVE grant `false`; no charge this run |

## Remaining notes

- Health ISF `GET /api/enterprise/nova-growth/schedules/cron` still returns HTTP **503** `growth_machine_access_required`. Growth’s own 15-minute cron is the path that wrote the 11:15:49 AM CT record.
- Public ISF echo still does not publish `demo_leads`.
- Cron secret values are not available on the agent VM; success is inferred from authenticated unattended ticks writing S2S ops reports.
- No spending, token rotation, outreach, or Stripe LIVE authorization changes.

## Autonomy verdict

**Independently operational for scheduled Enterprise sync and webhook ingress**, with owner/customer APIs still identity-gated. Demo-count public echo remains a reporting gap, not a classification regression on the live genuine count of 8.
