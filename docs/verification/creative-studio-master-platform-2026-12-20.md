# AMICOR Creative Studio — master platform checkpoint (2026-12-20)

This checkpoint records the internal production platform. It does not authorize merge, deployment, publication, or LIVE payments.

## Preserved acceptance

- Accepted five-second video checksum: `f3ad41b6c86ce3c1e6a0676459617dd5dc5296943f0159148b629974ddf50192`
- Rejected 30-second master checksum: `999e6230cacdcf00394e7f786ad168dd49495433aacaec0a7fa8aec1dfc0fc66`
- The five-second acceptance is not full-length commercial acceptance.
- The generated 15-second narration-only commercial is not owner-accepted.

## Shared platform

The ten divisions share one workspace API:

- `GET /api/nova/creative/production-platform/status`
- `GET /api/nova/creative/production-platform/projects`
- `POST /api/nova/creative/production-platform/projects`
- `GET /api/nova/creative/production-platform/projects/{project_id}`
- `POST /api/nova/creative/production-platform/projects/{project_id}/jobs`
- `POST /api/nova/creative/production-platform/jobs/{job_id}/cancel`
- `POST /api/nova/creative/production-platform/jobs/{job_id}/recover`

Jobs are tenant-scoped, reject spending ceilings above zero, and return the existing job when the same idempotency key is reused. Workspace records persist locally and recover after process memory is cleared. Recovery returns the saved job and does not resubmit work. Produced audio stays in the private workspace and is not given a public media URL.

Offline `produce` jobs can write local narration, two-character dialogue, captions, original instrumentals, WAV/MP3 exports, and faded soundtrack masters. They do not call paid video, singing, or image providers.

## Honest feature status

| Division | Working now | Not complete |
| --- | --- | --- |
| Commercial | Five-second accepted artifact, offline 15/30/60 quotes, local narration and caption planning, narration-only rights gate | Full-length genuine walking commercial is not accepted. The 15-second clip awaits owner review |
| Drama | Two-character script, locked identities, separate local voices, dialogue audio and captions | Verified multi-character performance video and lip sync |
| Cartoon | Identity lock, storyboard, local narration, and a local scene-card MP4 preview | Consistent episode animation |
| Kids movie | Age band, parental review hold, child-data refusal, local multi-scene narration and scene-card preview after review | Animated children's scenes |
| Movie | Shot planning, scene records, resumable local jobs, local narration assembly, and scene-card MP4 preview | Multi-scene cinematic rendering |
| Music | Song plan and original local composition with genre, tempo, key, rhythm, instrument, WAV/MP3, and stem export | Genuine singing. Spoken TTS is not singing |
| Music video | Lyric timing and a local lyric-video preview against the instrumental | Singing, dance, and music-synced performance picture |
| Soundtrack | Controlled original score, original chime or whoosh, authorship, license, checksum, fades, and mastering | Test tones remain uncleared |
| Voice | Local female and male narration, AMICOR pronunciation, speed control, consent-gated private recording upload, impersonation block | Additional languages |
| Editing | Local audio timeline, fades, mastering, MP3 export, caption files, and secure owner playback/download | Full video mastering suite |

## Verification

- Creative Studio regression: 254 passed, 2 skipped
- Local composition changes with genre, key, tempo, and rhythm
- Lyric-video and multi-scene MP4 previews are local and labeled preview-only
- Human recording upload requires consent and stays private
- Workspace backup and restore recover saved projects
- Concurrent identical requests resolve to one job
- Stripe TEST key names exist unbound, and the values are absent from this runtime
- Frontend job and import tests: 20 passed
- Unauthenticated platform status returns 401
- A non-owner signed-in account receives 403 on the platform status route
- Owner-scoped offline voice production completed with Piper, captions kept AMICOR, and speech used Ah-mih-kor
- Duplicate idempotency keys returned the same job
- Recovery returned the saved job and did not resubmit
- A spending ceiling above zero was rejected
- A second tenant could not read the first tenant's project

## Revenue

- Customer price planning figure: `$49`
- Actual verified revenue: `$0`
- Simulated checkout is not revenue
- Stripe TEST keys are not present in this runtime
- LIVE payments stay off
- Unpaid commercial quotes: 15 seconds `$2.31`, 30 seconds `$4.62`, 60 seconds `$9.24`
- Current prepaid balance after the authorized 15-second sequence: `$0.5863684`

## Rollback

Do not deploy from this checkpoint. If a later authorized deploy fails, redeploy `amicor-health-isf` to the previously recorded production commit only after confirming that commit is still the intended rollback target. Do not deploy `amicor-health-isf-py`. Do not rotate credentials.
