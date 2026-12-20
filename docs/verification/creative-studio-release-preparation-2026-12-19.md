# AMICOR Creative Studio — release preparation (2026-12-19)

This note records release preparation only. It does not authorize merge, production deployment, public publication, or LIVE payments.

## Preserved master

- Realistic 30-second commercial checksum: `999e6230cacdcf00394e7f786ad168dd49495433aacaec0a7fa8aec1dfc0fc66`
- Duration: 30.000 seconds
- Frame: 1080x1920 H.264 with AAC audio
- Cartoon 5-second animation remains experimental and is not part of the validated commercial master

## Production deploy instructions

Deploy only after separate owner approval.

1. Merge the approved Creative Studio branch into `main` only after owner review.
2. Deploy the existing Render service `amicor-health-isf` at `https://amicor-health-isf.onrender.com`. Do not rename the service or deploy the `amicor-health-isf-py` restore host as the canonical target.
3. Keep `NOVA_CREATIVE_VIDEO_LIVE_ENABLED`, `NOVA_CREATIVE_KLING_LIVE_ENABLED`, and `NOVA_CREATIVE_STRIPE_LIVE_ENABLED` off unless a later owner authorization turns them on.
4. Do not rotate credentials.
5. Confirm `/api/health/live` reports the approved deploy commit.
6. Confirm Creative Studio checkout remains TEST until LIVE payment activation is separately approved.

Current production read on 2026-12-19:

- `amicor-health-isf.onrender.com` deploy commit `cc7db38451e79e1d17ffd31f450bc33e6dddc292`
- `amicor-health-isf-py.onrender.com` deploy commit `90c75a4251867cc9ca4dd61118e43c04782bd5ca`

## Rollback instructions

1. In Render, redeploy `amicor-health-isf` to `cc7db38451e79e1d17ffd31f450bc33e6dddc292`.
2. Leave Kling and Stripe LIVE flags off.
3. Do not delete generated acceptance media, ops records, or order records.
4. Do not rotate credentials as part of rollback.
5. Confirm `/api/health/live` returns the rollback commit.

## Remaining release blockers

- Owner visual approval of the 30-second master is still required.
- edge-tts narration has no explicit commercial redistribution license.
- The soundtrack bed is a local synthetic test tone, not a cleared commercial music track.
- Stripe TEST keys are absent in this environment, so purchase verification is limited to the local TEST simulation.
- Generated media now lives under the private media root. Public `/static/generated/`, `/assets/generated/`, and `/media/nova-creative/` requests return 404.
- Customer delivery still requires owner visual approval, cleared narration rights, and cleared soundtrack rights.
- Production has not been deployed with this branch.
