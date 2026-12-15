# Interactive commercial engine + website rebrand — verification

Date: 2026-12-15 (America/Chicago)  
Branch: `cursor/interactive-commercial-rebrand-5675`  
Authorized by: AMICOR HEALTH ISF LLC

## Assignment outcomes

### 1. Interactive commercial / conversion engine

- First-party player overlays: Visit Website, Learn More, Book Appointment, Buy Now
- Default destinations on `https://getamicor.com` (store / contact / nova-today as appropriate)
- HTTPS destination validation rejects aggregators, platform homes, bare text
- QR payload + SVG marker for export prep; client can render scannable destination
- Platform caption pack + profile Website field (captions remain non-clickable)
- Consent-aware conversion events + Growth/Enterprise ops-strip summary
- Burned-in MP4 text explicitly non-clickable
- No unauthorized checkout, auto-publish, or paid advertising

API (owner-authenticated, existing `/api/nova/creative` prefix):

- `GET /click-destinations`
- `POST /projects/{id}/click-destination`
- `GET /projects/{id}/interactive-player`
- `POST /projects/{id}/conversion-event`
- `GET /projects/{id}/conversion-summary`

### 2. Website rebrand

- Ported PR #692 website tree onto this branch
- Added customer-facing catalog cards: **AMICOR AI Watch**, **AMICOR AI Glasses**
- Approved product display names present (Growth Agent, Operations Agent, Creative Studio, Work & Revenue, Casting & Auditions, Ask AMICOR, Snap, Today, VoiceLedger Pro, CFSS Budget Co-Pilot)
- Routes, Stripe IDs, auth, env vars, and legacy inquiry labels preserved
- **Trademark publication HOLD remains** — do not publish live getamicor.com until clearance

### 3. Narration / production quality

- Walking assemble continues to prefer approved `presenter_script`
- TTS pronunciation: `AMICOR` → `AH-mih-kor`; `getamicor.com` → `get AH-mih-kor dot com`
- Captions restore brand spelling (`AMICOR`, `getamicor.com`)
- Interactive player loads newest GENERATED video for CTA verification

### 4. Tests run (this cycle)

```
pytest backend/tests/test_nova_creative_interactive_commercial.py \
       backend/tests/test_nova_creative_offline_commercial.py \
       backend/tests/test_nova_creative_walking_script_precedence.py
→ 12 passed, 1 skipped

pytest website/tests/test_website_redesign.py
→ 12 passed
```

## Deployment readiness

| Item | Status |
|---|---|
| Code ready for review / staged deploy | YES |
| Live website rebrand publish | HOLD (trademark) |
| Paid generation / ads / auto-publish | OFF |
| Delivery freeze surfaces touched | NO |

## Remaining blockers

1. Trademark clearance before public website overwrite
2. Owner signed-in production smoke of interactive player + consent clicks on live host
3. Voice-license / host assemble already owner-driven; no redeploy required for narration-only path unless this branch is selected for Render tip
