# AMICOR Creative Studio — offline release preparation (2026-12-20)

This note records offline preparation only. It does not authorize merge, deployment, publication, paid generation, or LIVE payments.

## Accepted five-second artifact

- Owner acceptance applies only to checksum `f3ad41b6c86ce3c1e6a0676459617dd5dc5296943f0159148b629974ddf50192`.
- Approved narration checksum: `8922a38c940180d748df60fd50cb72f823476ee90a37f5a89d44cd0f42c5b816`.
- Approved full-body reference checksum: `02913dd3dddf06650d57d00bf664928a8a7bdf2ca77f3c3b645a78687bd428a2`.
- Observed five-second test cost: `$0.63`.
- Reported prepaid balance after that test: `$2.4763684`.
- The rejected 30-second master remains checksum `999e6230cacdcf00394e7f786ad168dd49495433aacaec0a7fa8aec1dfc0fc66` and is not approved.
- Five-second acceptance is not full-length commercial acceptance.

Media stays in the private Creative Studio media root and local review artifacts. Public `/static/generated/`, `/assets/generated/`, and `/media/nova-creative/` requests remain blocked.

## Offline workflow

- 15, 30, and 60 second walking previews stay local and preview-only.
- Storyboard beats remain walking, turning, standing, and hand gesture, with the approved presenter identity lock.
- Two-character dialogue uses separate local voices: LJ Speech female and Norman male. Audible dialogue is planned, not commercially accepted.
- Captions keep `AMICOR`. Speech uses `Ah-mih-kor`, approved as `AH-mih-kor`.
- Deterministic tests no longer call edge-tts or Microsoft Edge Read Aloud.
- Local Piper narration is used when the engine and public-domain model are installed. The engine bundle is not stored in git.

## Licensing

- LJ Speech and Norman model cards record public-domain voices.
- The archived Piper engine is MIT. Bundled espeak-ng is GPL-3.0, so redistributing the engine needs a separate license review.
- edge-tts remains commercially uncleared and is rejected for customer delivery.
- The current soundtrack bed is a synthetic test tone. Soundtrack rights stay RED until an AMICOR-original or licensed bed is recorded.

## Stripe TEST

- This environment has no Stripe secret, so runtime mode is `unconfigured`.
- `real_test_checkout_available` is false.
- `local_test_simulation_available` is true.
- Local simulation is not an actual Stripe TEST charge.
- LIVE checkout stays unavailable while `NOVA_CREATIVE_STRIPE_LIVE_ENABLED` is off.

## Customer pricing and unit economics

These are planning figures, not recorded revenue.

| Item | Amount |
| --- | ---: |
| Customer price for one 30-second commercial | $49.00 |
| Planning motion cost, 30 seconds at $0.14 | $4.20 |
| Planning lip-sync cost, 30 seconds at $0.014 | $0.42 |
| Planning narration | $0.00 |
| Planning processing | $0.05 |
| Planning internal total | $4.67 |
| Planning remainder before overhead | $44.33 |
| Observed five-second acceptance cost | $0.63 |
| Acceptance ceiling | $6.00 |
| Checkout render ceiling | $8.00 |

Sales remain disabled. Actual revenue is `$0`.

## Release blockers

- The 30-second commercial is rejected and unapproved.
- Full-length genuine walking-and-talking video has not been generated or accepted.
- Soundtrack rights are not cleared.
- Actual Stripe TEST keys are absent in this environment.
- Customer delivery, publication, merge, and deployment are not authorized.
- Production has not been deployed with this branch.

## Deployment and rollback

Do not deploy from this preparation.

If a later owner authorization approves deployment:

1. Merge only after separate owner review.
2. Deploy the existing Render service `amicor-health-isf`. Do not rename it and do not deploy `amicor-health-isf-py`.
3. Keep video, Kling, and Stripe LIVE flags off.
4. Do not rotate credentials.

Rollback, if a later deploy is approved and then fails:

1. Redeploy `amicor-health-isf` to the previously recorded production commit `cc7db38451e79e1d17ffd31f450bc33e6dddc292`, after confirming that commit is still the intended rollback target.
2. Leave LIVE flags off.
3. Do not delete acceptance media, ops records, or order records.
4. Confirm `/api/health/live` returns the rollback commit.
