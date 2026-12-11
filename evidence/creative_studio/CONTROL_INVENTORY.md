# Creative Studio control inventory (acceptance harness)

Source tip: `a5465f59` / branch `cursor/creative-studio-acceptance-266f`  
Method: static HTML/JS cross-check + API route enumeration + TestClient probes (no LIVE Stripe, no paid providers).  
Generated: 2026-12-11T08:25:34Z

## Totals

| Metric | Count |
|---|---|
| HTML element ids (index.html) | 185 |
| Buttons with ids | 75 |
| Buttons wired (by id or `[data-action]` delegation) | 79 / 79 |
| Forms | 6 (6 wired) |
| API routes on `router` + `webhook_router` | 76 |
| Controls marked FAIL (dead / missing handler) | **0** |
| API probe FAILs | **0** |
| Desktop/mobile interactive auth click-through | Pending hosted session |

## Lifecycle buttons

| Control | HTML | JS | Result |
|---|---|---|---|
| `project-duplicate` | True | True | PASS |
| `project-soft-delete` | True | True | PASS |
| `project-restore` | True | True | PASS |
| `project-show-deleted` | True | True | PASS |

## API probe results

| Probe | Result | Detail |
|---|---|---|
| `api_project_create` | PASS | cproj_5e1d22f08d47 |
| `api_project_patch` | PASS | UPDATED |
| `api_project_duplicate` | PASS | cproj_fa44f50c76a3 |
| `api_project_soft_delete` | PASS | DELETED |
| `api_project_list_active` | PASS | count=1 deleted_hidden=True |
| `api_project_list_include_deleted` | PASS | count=2 found_deleted=True include_deleted=True |
| `api_project_restore` | PASS | RESTORED |
| `api_checkout_start_fake` | PASS | order=cso_6a651c44a032 mode=test_fake |
| `api_checkout_complete_test` | PASS | paid |
| `webhook_unsigned_reject` | PASS | Missing Stripe-Signature header. |
| `webhook_http_unsigned_reject` | PASS | status=400 body={"detail":"Missing Stripe-Signature header."} |
| `live_stripe_disabled` | PASS | NOVA_CREATIVE_STRIPE_LIVE_ENABLED=None |

## Wiring notes

- Generate steps `action-script` … `action-export` use `data-action` delegation in `creative.js` (not literal id listeners).
- Drama `drama-plan|motion|voices|render` bind via `$("drama-" + action)`.
- Companion scripts scanned: auth-session-guard.js, creative.js, calendar.js, director.js.
- First-shot / fal / provider commercial submit paths remain LIVE-gated.
- Playwright: installed; viewport notes use static CSS + API coverage (4 `@media` blocks).

## Representative control map (Studio index)

| Control | Type | Expected API / behavior | Result |
|---|---|---|---|
| sign-in-toggle / login-form | auth | session login | PASS (wired) |
| staging-register-form | auth | staging register | PASS (wired; staging-only) |
| project-form / project-create-btn | form | `POST /projects` | PASS |
| project-save-settings | button | `PATCH /projects/{id}` | PASS |
| project-duplicate | button | `POST /projects/{id}/duplicate` | PASS |
| project-soft-delete | button | `POST /projects/{id}/soft-delete` | PASS |
| project-restore | button | `POST /projects/{id}/restore` | PASS |
| project-show-deleted | button | `GET /projects?include_deleted=true` | PASS |
| brand-form | form | brand create/attach | PASS |
| brief-form | form | brief save | PASS |
| start-studio-checkout | button | `POST .../checkout` | PASS (LIVE off) |
| complete-studio-test-checkout | button | `POST .../complete-test` | PASS (TEST sim) |
| data-action script/caption/storyboard/image/video/voice/export | buttons | generate/* + export | PASS (delegation) |
| submit-first-shot | button | first-shot generate (gated) | RISK — LIVE flag required |

## Auth / project lifecycle coverage (code + tests)

| Capability | Status |
|---|---|
| Sign-in / sign-out | UI + session guard present |
| Project create / list / get / patch | API + UI — harness PASS |
| Duplicate project | First-class control + API — harness measured |
| Secure soft-delete + restore | First-class control + API — harness measured |
| Recovery plan | `project-recovery-plan` API present |
| Tenant isolation on assets | owner-scoped service + delivery grants |

## Measured FAILs

_None — all measured controls and API probes passed._

## RISK / gated

- **submit-first-shot**: id_listener_or_ref; LIVE/provider gated
- **preview-talking-presenter**: id_listener_or_ref; LIVE/provider gated

## Desktop / mobile notes

- Desktop: Covered via static index.html + creative.js wiring inventory; no headed browser session in this harness VM.
- Mobile: index.html uses responsive layout (creative.css); interactive auth click-through still pending hosted staging.
- Method: static_html_css_api
