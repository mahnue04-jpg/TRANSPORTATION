# AMICOR Nova Creative Studio — Final Completion Evidence

**Date:** 2026-12-14 (America/Chicago)  
**Branch:** `cursor/nova-creative-production-complete-3528`  
**PR:** https://github.com/mahnue04-jpg/TRANSPORTATION/pull/687  
**Production base (correct):** `fix/creative-studio-restore-page-20261031`  
**Do not:** merge draft PR #413 into `main`

## 1. Manual Deploy (owner action required)

Render service `amicor-health-isf` uses a Manual Deploy workflow for the Creative production branch.

1. Merge PR #687 into `fix/creative-studio-restore-page-20261031` (or deploy that PR branch).
2. In Render → `amicor-health-isf` → **Manual Deploy** from `fix/creative-studio-restore-page-20261031`.
3. Confirm health: `GET /api/health` and `GET /nova/creative` + `GET /nova/creative/` both return Creative Studio.
4. Confirm Growth still linked: `GET /api/enterprise/nova-growth/self-check` → `operations_linked=true`, `bidirectional=true`.

This agent cannot press Render Manual Deploy without owner dashboard access. **No #413 → main.**

## 2. Trailing-slash fix

`@app.get("/nova/creative")` and `@app.get("/nova/creative/")` both serve `static/nova-creative/index.html` (no SPA catch-all).

Live today (pre-deploy): `/nova/creative` = Creative Studio; `/nova/creative/` = wrong shell. Post-deploy both must match.

## 3. Durable media (existing Render disk)

- Root: `/data/onboarding_docs/nova_creative_media` when the existing `onboarding-docs` disk is mounted (`render.yaml`).
- Helper: `media_durability.py` + guardrails `MEDIA_STORAGE`.
- Auth download preferred; owner-preview uses HMAC token (not public publish).
- Same disk family as Growth ops reports — **no new infrastructure**.

## 4. Creative job strip + Central sync

- `commercial_products_report.products.creative_studio` status strip
- Durable ops snapshot: `/data/onboarding_docs/nova_creative_ops_status.json`
- Enterprise dashboard payload field: `nova_creative`
- Studio UI: job strip + Growth/Central import form (prepare-only)

## 5. Free 15 / 30 / 60 assemble (validated locally)

| Duration | pipeline_ok | video | raw narration | visual | CTA |
|---|---|---|---|---|---|
| 15s | true | 15.0 | 13.2 | genova_photoreal_plate | getamicor.com/nova-today |
| 30s | true | 30.0 | 26.42 | genova_photoreal_plate | getamicor.com/nova-today |
| 60s | true | 60.0 | 56.16 | genova_photoreal_plate | getamicor.com/nova-today |

Artifacts: `/opt/cursor/artifacts/amicor-creative-studio-{15,30,60}s-acceptance.mp4`  
Route: `POST /api/nova/creative/projects/{id}/assemble/walking-commercial` with `{duration_seconds: 15|30|60}`

## 6. Image generate / edit / restore

| Capability | Functional without spend? | Spend-gated? |
|---|---|---|
| Routes `/generate/image`, `/generate/image-edit` (edit/restore/…) | Routes exist | **Yes** — `NOVA_CREATIVE_IMAGE_LIVE_ENABLED` + budget confirm |
| Free walking assemble (edge-tts + Genova plate) | **Yes** | No |
| Paid photoreal Kling/D-ID motion | No | **Yes — owner approval dependency** |

Guardrails expose `CAPABILITY_LABELS` for this distinction.

## 7–9. Genova / desktop-mobile / Growth

- Genova plate identity preserved on 15/30/60 acceptance renders; AMICOR TTS `AH-mih-kor`; captions `AMICOR`.
- UI viewport + `@media (max-width:420px)` retained; Creative page serves mobile-vertical 9:16 commercials.
- Growth self-check (live): `connected=true`, `operations_linked=true`, `bidirectional=true` — preserved.

## 10. Secure owner-preview link

- Mint: `POST /api/nova/creative/projects/{id}/assets/{asset_id}/owner-preview`
- Play: `GET /api/nova/creative/owner-preview/{token}` (HMAC, expiring, `Cache-Control: private, no-store`, `X-Amicor-Publish-Ready: false`)
- Assemble responses include `owner_preview.preview_path`
- Not publishing; not a public StaticFiles share

## 11. Tests

```
pytest tests/test_nova_creative_final_completion.py \
       tests/test_nova_creative_caption_fallback.py \
       tests/test_nova_creative_export_pipeline_gate.py \
       tests/test_nova_creative_director_growth_plan.py \
       tests/test_nova_creative_central_assignment.py
```

Result this cycle: **24 passed**.

## Remaining limitations (do not claim fully complete)

1. **Manual Deploy not yet executed** on Render — trailing-slash and new APIs are code-complete pending owner deploy.
2. **Paid photoreal motion** (Kling/D-ID) remains an **owner-approval / credit** dependency — separately identified, not claimed complete.
3. Live image generate/edit/restore remains **spend-gated OFF** by design.
4. Public `/media/nova-creative` StaticFiles mount remains for known basenames; prefer auth download + owner-preview for commercials.
5. Enterprise UI (`health-isf.js`) still does not render a visual Creative strip (API `nova_creative` field is present).

## Commercial readiness

**Prepare-only READY** for owner review on free 15/30/60 Genova walking commercials after Manual Deploy.  
**Not publish-ready.** **Not** paid talking-head complete.
