# AMICOR Creative Studio — provider acceptance (2026-12-19)

**Branch:** `cursor/creative-studio-production-batch-ec40`  
**Mode:** read-only inventory and dry-run sequence. No billable generation.

## Credential presence

| Credential / flag | Presence |
|---|---|
| `FAL_KEY` | present |
| `OPENAI_API_KEY` | absent |
| Runway / D-ID keys | absent |
| Image / video / Kling live flags | OFF / unset |
| `NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD` | unset |

Studio still-image adapter: OpenAI `gpt-image-2`.  
fal still-image models: catalog-active, not wired into Studio.

## Read-only fal checks

- `GET https://api.fal.ai/v1/models` returned active `fal-ai/flux/schnell`, `fal-ai/flux/dev`, Kling v3 Pro image-to-video, and Kling lipsync.
- Authenticated `GET https://api.fal.ai/v1/models/pricing` returned:
  - schnell `$0.003` / megapixel
  - flux dev `$0.025` / megapixel
  - Kling v3 Pro `$0.14` / second
  - lipsync `$0.014` / unit
- Authenticated billing read returned HTTP 403. Prepaid balance is not confirmed.

Public Kling model page still lists `$0.112`/s audio off. Acceptance ceilings use the authenticated pricing API rate.

OpenAI `gpt-image-2` documented portrait rate: `$0.005` low / `$0.041` medium at `1024x1536`. That path cannot run here because the OpenAI key is absent.

## Dry-run sequence

1. Two photorealistic stills
2. Two cartoon stills
3. 5s cartoon motion
4. 5s human motion
5. 30s commercial

Each step has a cost ceiling, stop conditions, provenance fields, and owner visual review. Local illustrated previews are not acceptance artifacts.

FLUX Schnell acceptance stills use `portrait_16_9` (`576x1024`), billed as 1 megapixel at `$0.003` each.

Requoted sequence total: **$5.710**.

Owner authorization allows up to `$6` cumulative from verified prepaid credits only. On 2026-12-19 the authenticated billing read again returned HTTP 403, so still acceptance stopped with **$0** charged.

## Repro

`GET /api/nova/creative/provider-acceptance`

No merge, deploy, credential rotation, credit purchase, LIVE payments, or publication.
