# Backend-only interactive commercial — Render deploy prep

Date: 2026-12-15 (America/Chicago)  
Branch: `cursor/interactive-commercial-backend-5675`  
Base: `fix/creative-studio-restore-page-20261031` (current live tip lineage)

## Owner directive addressed

- Prepare **backend-only** production PR excluding `website/`
- Keep public website trademark hold
- Viewer-facing CTAs without owner login for explicitly approved media
- Never expose owner-preview tokens on the public path
- Consent-aware tracking + authorized Buy Now (first-party store link only)
- No spend / token rotation / public website publishing

## Cloudflare / website publish gate evidence

| Fact | Evidence |
|---|---|
| `website/wrangler.toml` has **no** production git-branch pin | File only names Pages project `amicor-public`, KV bindings, and vars — no `production_branch` field |
| README trademark hold is documentation, not an enforcement gate | Acknowledged; this backend-only PR therefore **contains zero `website/` diffs** |
| Render host deploys backend/static Creative Studio, not Cloudflare Pages | Production tip `amicor-health-isf-py.onrender.com` |
| Cloudflare Pages production branch is dashboard-configured | Not independently readable from repo alone; excluding `website/` removes this PR from Pages publish surface |

## Public viewer CTA path

Owner (signed-in) approves one GENERATED video:

`POST /api/nova/creative/projects/{id}/assets/{asset_id}/approve-public-viewer`

Viewer (no login):

- Page: `/static/nova-creative/public-commercial.html?slug=pub_…`
- Config: `GET /api/nova/creative/public/commercial/{slug}`
- Media: `GET /api/nova/creative/public/commercial/{slug}/media`
- Conversion: `POST /api/nova/creative/public/commercial/{slug}/conversion-event` (consent required to record)

Guarantees:

- Response sets `owner_preview_token: null`
- `unauthorized_checkout: false` / Buy Now → `https://getamicor.com/store/`
- Burned-in MP4 text remains non-clickable
- No social auto-publish

## Tests

```
pytest backend/tests/test_nova_creative_interactive_commercial.py \
       backend/tests/test_nova_creative_public_viewer.py
```
