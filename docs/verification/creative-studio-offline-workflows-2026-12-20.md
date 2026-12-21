# Creative Studio offline workflows (2026-12-20)

This checkpoint continues PR #730 from `a51dfc18`. It does not authorize merge, deployment, publication, sales, or LIVE payments. Additional spending stayed at $0. No paid provider was called.

## Preserved media

- Five-second accepted checksum: `f3ad41b6c86ce3c1e6a0676459617dd5dc5296943f0159148b629974ddf50192`
- Rejected 30-second master checksum: `999e6230cacdcf00394e7f786ad168dd49495433aacaec0a7fa8aec1dfc0fc66`
- Fifteen-second commercial checksum: `d68348c41d2fc0aece2739c7c123ae16fb9df78fa0253ee98b9aa848f4591383`
- Duration 14.93 seconds, H.264/AAC, mean volume -19.0 dB, max -1.4 dB
- Captions keep AMICOR. The end caption and frame show `getamicor.com`.
- The 7-second frame still needs owner review of hand shape. Lip sync is unverified.
- Owner acceptance is not claimed.

## Offline workflows

Commercial 15/30/60, drama, cartoon, kids, movie, music, music video, soundtrack, voice, and editing can run as internal offline jobs. Scene-card and lyric-video outputs are previews. Genuine singing, cinematic animation, and verified performance motion stay blocked.

## Controls

- Spend ceiling above $0 is rejected.
- Owner minting is required for the 15-second review link. Unsigned mint returned 401. Staff mint returned 403.
- Signed playback supports byte ranges and attachment download.
- Tenant isolation, concurrent idempotency, cancellation, and resume are covered by the production-platform tests.

## Tests

- Production platform: 25 passed after resume now reloads workspace.json under the file lock and walks past a failed resume written by another process
- Creative, delivery, ops-report, Growth S2S, and Stripe-gate batch: 237 passed
- Backend diagnostic suites rerun locally: Stripe billing 10, casting database 15, cross-page 41 and 36, marketplace 9, work and revenue 320
- Node checks from the diagnostic workflow passed, including 13 Creative job tests and 7 import tests
- Local Postgres readiness probe returned HTTP 200 and `overall_status: ready`

## Commercial verification

Offline 15/30/60 produce completed with local narration, AMICOR captions, `getamicor.com`, H.264/AAC previews, and editing assembly exports at 15.0, 30.0, and 60.0 seconds. Spoken narration lasted 9.252, 12.102, and 23.654 seconds and was padded to the requested duration. These files are preview-only. Lip sync is unverified. Preserved checksums stayed unchanged.

## Connectivity and checkout

Owner reads of `/api/nova/creative/ops-report` and `/api/nova/creative/enterprise-status` returned 200. Unauthenticated reads returned 401 locally and on `https://amicor-health-isf.onrender.com`. The Operations Agent snapshot was present, not fabricated, outreach off, and actual revenue 0 cents. Production Growth self-check returned 503 because `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` is not configured. Stripe TEST secret, publishable, and webhook values were absent, so no real TEST checkout session was created. A local simulated checkout marked one $49 order paid and queued production. That simulation is not a Stripe TEST charge. LIVE remains disabled.

Creative Studio customer price remains $49. Sales remain disabled. Owner acceptance of the 15-second commercial is not claimed.
