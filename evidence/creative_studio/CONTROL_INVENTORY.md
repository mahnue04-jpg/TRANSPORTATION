# Creative Studio control inventory (Phase 1)

Source tip: `e6d156ec` / branch `cursor/creative-studio-acceptance-266f`  
Method: static HTML/JS cross-check + API route enumeration. Interactive browser click-through of authenticated flows still pending hosted staging.

## Totals

| Metric | Count |
|---|---|
| HTML element ids (index.html) | 181 |
| Buttons with ids | 71 |
| Buttons wired (by id or `[data-action]` delegation) | 71 |
| Forms | 6 (all wired) |
| API routes on `router` + `webhook_router` | 73 |
| Controls marked FAIL (dead / missing handler) | **0 confirmed dead** after correcting false positives |
| Controls marked RISK / gated | See below |
| Desktop/mobile interactive auth click-through | Pending hosted session |

## Wiring notes

- Generate steps `action-script` … `action-export` use `data-action` delegation in `creative.js` (not literal id listeners).
- Drama `drama-plan|motion|voices|render` bind via `$("drama-" + action)`.
- First-shot / fal / provider commercial submit paths remain LIVE-gated.

## Representative control map (Studio index)

| Control | Type | Expected API / behavior | Result |
|---|---|---|---|
| sign-in-toggle / login-form | auth | session login | PASS (wired) |
| staging-register-form | auth | staging register | PASS (wired; staging-only) |
| project-form / project-create-btn | form | `POST /projects` | PASS |
| project-save-settings | button | `PATCH /projects/{id}` | PASS |
| brand-form | form | brand create/attach | PASS |
| brief-form | form | brief save | PASS |
| build-walking-commercial-30s | button | `POST .../assemble/walking-commercial-30s` | PASS |
| build-walking-presenter | button | walking proof assemble | PASS |
| build-offline-montage | button | offline commercial | PASS |
| start-studio-checkout | button | `POST .../checkout` | PASS (LIVE off) |
| complete-studio-test-checkout | button | `POST .../complete-test` | PASS (TEST sim) |
| data-action script/caption/storyboard/image/video/voice/export | buttons | generate/* + export | PASS (delegation) |
| drama-sample / drama-* actions | buttons | drama sample + drama/* | PASS |
| submit-first-shot | button | first-shot generate (gated) | RISK — LIVE flag required |
| preview-talking-presenter | button | D-ID presenter | RISK — provider LIVE + DID key |
| calendar-form | form | calendar planning only | PASS |
| casting sandbox/preview pages | separate HTML | casting routers | PASS (isolated surfaces) |

## Auth / project lifecycle coverage (code + tests)

| Capability | Status |
|---|---|
| Sign-in / sign-out | UI + session guard present |
| Project create / list / get / patch | API + UI |
| Duplicate project | Not a first-class control — GAP |
| Secure delete | Soft/clear asset helpers present; confirm hard-delete policy — GAP to verify |
| Recovery plan | `project-recovery-plan` API present |
| Tenant isolation on assets | owner-scoped service + delivery grants |

## Defects identified this pass

1. **False-dead inventory risk**: naive id-string scans mislabel `data-action` and dynamic drama binders — inventory method corrected.
2. **Misleading commercial marketing risk** (product, not a dead button): public $49 offer must not imply movies/cartoons/drama are sellable until those lanes pass photoreal QC (owner directive).
3. **Authenticated desktop/mobile click-through** on production/staging not completed in this empty New Project VM (no linked Render session here).

## Repairs applied this pass

- None required for confirmed dead handlers in `index.html` generate/drama sets.
- Evidence docs + four local production MP4s added under `evidence/creative_studio/`.


## Follow-up repairs (control audit findings)

| Defect | Repair |
|---|---|
| `action-export` BUTTON_AUDIT staged as `platform_exports_prepare` while UI posts `.../export` markdown | Mapped audit stage to `export_markdown_package` |
| Studio Guide copy claimed long-form/presenter rendering “not yet connected” | Clarified local offline/walking paths vs owner-gated paid long-form |
