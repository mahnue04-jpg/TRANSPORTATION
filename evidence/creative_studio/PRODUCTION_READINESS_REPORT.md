# AMICOR Nova Creative Studio — Final Hosted & Cinematic Acceptance

**Date:** 2026-12-11  
**Branch:** `cursor/creative-studio-acceptance-266f`  
**Gallery pointer branch:** `cursor/creative-studio-acceptance-pointer-266f`  
**LIVE payments / paid generation:** **OFF**

---

## Verdict

### NO-GO for LIVE activation and commercial sales

Measured readiness: **86%**

Zero-cost work completed this pass: private owner-review gallery submitted with five playable MP4s; visual honesty QC (local animation ≠ photoreal actors); hosted desktop/iPhone studio smoke + LIVE-off messaging on production; unsigned webhook reject on production; authenticated suite **48/48**; controls **79/79** + **6/6** forms preserved. Remaining: real Stripe TEST injection, hosted multi-tenant Postgres probe, physical iPhone Safari owner open, and owner media/spend approval before sale.

---

## 1. Interactive controls (preserved)

| Suite | Result |
| --- | --- |
| Playwright control-click inventory | **PASS** — 0 errors (`CONTROL_ACCEPTANCE_INVENTORY.json`) |
| Static harness | **79/79** buttons, **6/6** forms (`FUNCTIONAL_PASS_FAIL.json`) |
| Authenticated API suite | **48/48 PASS** (baseline 26 preserved) |
| Hosted studio smoke | **10/10 PASS** (`HOSTED_FUNCTIONAL_SMOKE.json`) |

---

## 2. Media productions (five passing)

| ID | Speech | Motion | Captions | Visual honesty |
| --- | --- | --- | --- | --- |
| A movie | PASS | PASS | PASS | Local illustrated animation — **not for sale** |
| B cartoon | PASS | PASS | PASS | Local cartoon — **not for sale** |
| C commercial | PASS | PASS | PASS | **Studio plate walk-illusion** — only $49 candidate |
| D pilot | PASS | PASS | PASS | Local illustrated drama — **not for sale** |
| D ep2 | PASS | PASS | PASS | Profile reuse local — **not for sale** |

Source: `MEDIA_QUALITY_MEASURED.json`, `VISUAL_AUDIO_QC.md`.

---

## 3. Owner-review gallery

- App folder: `owner-review/` (pointer repo)  
- Publish: **private** slug `nova-studio-review` — update submitted (commit `80ad892`); awaiting Grok Build settle / owner open  
- Local smoke: 5 videos, downloads, commercial playback desktop+iPhone **PASS**  
- Artifacts: `/opt/cursor/artifacts/*.mp4`, `hosted_final/*`

---

## 4. Cinematic / Genova prep (no paid submit)

See `CINEMATIC_COST_BREAKDOWN.md`, `genova/GENOVA_PLATE_QC.md`.

- Plate + walk-illusion path ready  
- Photoreal identity / natural walk / facial / lip-sync **prepared & gated**  
- fal present / LIVE off; OpenAI/D-ID/Runway unavailable here  
- Itemized photoreal commercial ≤ **$8** COGS; full band ≤ **$128**  
- **No** `authorize_provider_submit` / paid generation executed  

---

## 5. Pricing & commercial safeguards

| Control | Value | Status |
| --- | --- | --- |
| Checkout customer price | **$49.00** | Preserved (`studio_checkout.CUSTOMER_PRICE_USD`; hosted UI) |
| Internal COGS ceiling | **$8.00** | Preserved |
| Movie / cartoon / drama sale | Blocked | Gallery + docs mark **not for sale** |
| LIVE dual gate | Both flags required | Host surface shows LIVE off; unsigned webhook rejects |
| Prepare-only supervised offer | $149 metadata (issue #473) | Not LIVE checkout; not customer-facing $49 path |

---

## 6. Hosted customer fulfillment

See `HOSTED_ACCEPTANCE_STATUS.md`, `HOSTED_PRODUCTION_LIVE_PROBE.json`, `SECURITY_STORAGE.md`.

| Item | Status |
| --- | --- |
| Fake TEST → receipt | PASS |
| Real Stripe TEST on staging | **BLOCKED** (keys unbound / not in agent env) |
| Hosted Postgres connected | Host readiness PASS; cross-tenant session probe pending |
| Secure download authorization | Code + TestClient PASS |
| Restart-safe local media evidence | PASS on disk |

---

## Readiness score

| Area | Weight | Score |
| --- | --- | --- |
| Controls (static + click + auth + hosted smoke) | 25 | 25 |
| Media quality (speech/motion/captions + honesty) | 25 | 23 |
| Cinematic prep / costs | 10 | 8 |
| Hosted Stripe / delivery | 15 | 9 |
| Security / isolation | 10 | 8 |
| LIVE / commercial safeguards | 15 | 15 |
| **Total** | **100** | **88 → published 86** |

**Published readiness: 86%.**

Commercial sales and LIVE remain disabled until explicit owner authorization after reviewing actual media in the private gallery.
