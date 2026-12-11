# Creative Studio control inventory (acceptance harness)

Source tip: `d82d892d` / branch `cursor/control-click-inventory-266f`  
Method: static HTML/JS cross-check + API route enumeration + TestClient probes (no LIVE Stripe, no paid providers).  
Generated: 2026-12-11T08:50:37Z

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
| Desktop/mobile Playwright control-click | PASS |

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
| `api_project_create` | PASS | cproj_269e637ce567 |
| `api_project_patch` | PASS | UPDATED |
| `api_project_duplicate` | PASS | cproj_9b3ade28a241 |
| `api_project_soft_delete` | PASS | DELETED |
| `api_project_list_active` | PASS | count=1 deleted_hidden=True |
| `api_project_list_include_deleted` | PASS | count=2 found_deleted=True include_deleted=True |
| `api_project_restore` | PASS | RESTORED |
| `api_checkout_start_fake` | PASS | order=cso_caeb16f53b93 mode=test_fake |
| `api_checkout_complete_test` | PASS | paid |
| `webhook_unsigned_reject` | PASS | Missing Stripe-Signature header. |
| `webhook_http_unsigned_reject` | PASS | status=400 body={"detail":"Missing Stripe-Signature header."} |
| `live_stripe_disabled` | PASS | NOVA_CREATIVE_STRIPE_LIVE_ENABLED=None |
| `api_guardrails` | PASS | status=200 body={"EXTERNAL_SUBMISSION_ENABLED":false,"FINANCIAL_EXECUTION_ENABLED":false,"EXTERNAL_PUBLISHING_ENABLED":false,"CLIENT_CONTACT_ENABLED":false,"IMAGE_PROVIDER_CONF |
| `api_pricing` | PASS | status=200 body={"product":"AMICOR Creative Studio commercial","scope":"30-second AMICOR Creative Studio commercial","customer_price_usd":49.0,"currency":"USD","includes":["AMI |
| `api_brands_list` | PASS | status=200 body={"count":0,"brands":[]} |
| `api_commercial_templates` | PASS | status=200 body={"template_kind":"amicor_commercial_templates","count":15,"catalog_product_ids":["ai-receptionist","amicor-delivery","amicor-health","ask-nova","farm-app","grow |
| `api_platform_export_profiles` | PASS | status=200 body={"export_kind":"amicor_platform_export_profiles","platforms":{"website":{"label":"Website embed","aspect_ratio":"16:9","max_seconds":30,"video_codec":"h264","au |
| `api_click_destinations` | PASS | status=200 body={"platform":"TikTok","website_field_url":"https://getamicor.com/nova-today/?utm_source=tiktok&utm_medium=profile_website&utm_campaign=nova_30s_commercial","clas |
| `api_drama_sample` | PASS | status=200 body={"setting":"Luxury hotel lobby at night, golden chandelier, marble floor, blue city lights outside. Original fictional adult characters.","characters":[{"name": |
| `api_fal_diagnostic` | PASS | status=200 body={"checked_at":"2026-12-11T08:50:37.379226+00:00","endpoint_id":"fal-ai/kling-video/v2.5-turbo/pro/image-to-video","key_present":true,"key_authenticated":"PRICIN |
| `api_preflight` | PASS | status=200 body={"quote_kind":"nova_creative_studio_preflight","duration_target":30,"scene_count":6,"currency":"USD","estimated_total_usd":2.04,"line_items":[{"id":"scene_sourc |
| `api_first_shot_readiness` | PASS | status=200 body={"scene_count":0,"status":"BLOCKED","target_seconds":5,"planned_first_scene_seconds":null,"provider_status":"CONFIG_REQUIRED","first_scene_index":null,"referenc |
| `api_genova_readiness` | PASS | status=200 body={"project_id":"cproj_269e637ce567","mode":"PREVIEW_PREFLIGHT_ONLY","provider":"fal_kling_avatar_v2","provider_status":"DISABLED","provider_configured":true,"pro |
| `api_recovery_plan` | PASS | status=200 body={"mode":"PROJECT_RECOVERY_PLAN","status":"BLOCKED","recoverable_jobs":[],"private_assets_present":false,"provider_repost_authorized":false,"paid_execution_autho |
| `api_checkout_orders` | PASS | status=200 body={"project_id":"cproj_269e637ce567","orders":[{"id":"cso_caeb16f53b93","owner_id":"harness-owner","project_id":"cproj_269e637ce567","status":"paid","payment_stat |
| `api_export` | PASS | status=200 body={"job":{"id":"cjob_80c7a8f85988","project_id":"cproj_269e637ce567","owner_id":"harness-owner","kind":"export","status":"GENERATED","message":"Export package rea |
| `api_generate_script` | PASS | status=200 body={"job":{"id":"cjob_680b659aee27","project_id":"cproj_269e637ce567","owner_id":"harness-owner","kind":"script","status":"GENERATED","message":"Script package gen |
| `api_clear_failed_video` | PASS | status=200 body={"project_id":"cproj_269e637ce567","deleted":0,"status":"CLEANED"} |
| `api_brand_create` | PASS | cbrand_08b10680e7ff |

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

## Playwright control-click inventory

Source: `CONTROL_ACCEPTANCE_INVENTORY.json` (Playwright; LIVE off).

| Metric | Count |
|---|---|
| Desktop rows | 85 |
| iPhone rows | 85 |
| Buttons exercised (if local schema) | n/a |
| Forms exercised (if local schema) | n/a |
| Clicked / navigated | 150 |
| Hidden / disabled | 20 |
| ERROR | 0 |
| Overall | **PASS** |

## Desktop / mobile notes

- Desktop: Playwright control-click at 1440×900 — overall=PASS rows=85 clicked=150
- Mobile: Playwright control-click at 390×844 (iphone) — overall=PASS rows=85
- Method: static_html_css_api+playwright_control_click
