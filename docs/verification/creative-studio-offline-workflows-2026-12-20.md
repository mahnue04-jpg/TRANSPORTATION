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

- Production platform: 25 passed after the domain-safe beat split, changed-file staging commit, read-only cross-process wait, and stable resume key
- Owner preview, release security, and offline commercial: 11 passed, 1 skipped
- Earlier broader regression set remains separate: 32 passed, 1 skipped

Creative Studio customer price remains $49. Sales remain disabled. Stripe TEST values were absent, so no TEST checkout was run.
