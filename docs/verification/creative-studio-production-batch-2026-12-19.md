# AMICOR Creative Studio — production batch (2026-12-19)

**Checkpoint preserved:** PR #726 head `08620e7f`  
**Branch:** `cursor/creative-studio-production-batch-ec40`  
**Gates unchanged:** `genuine_motion_certified` remains fail-closed. Still previews are not genuine motion.

## Reused / repaired

| Item | Prior state | This batch |
|---|---|---|
| Soundtrack mix + ducking | Not implemented; only `music_mood_note` | Offline mix of synthetic/user-supplied/licensed beds with sidechain ducking |
| Two-character drama timeline | Timeline existed without identity keys | Identity continuity metadata and voice-drift rejection |
| 15/30/60 export validation | Duration bands existed in export/preview paths | Playable MP4 + audio + captions validator |
| Enterprise status/cost | Tenant ops snapshot existed | Sandbox planning-cost report on enterprise-status |

Original music, hip-hop, vocals, and mastering remain unimplemented.

## Containment repair

Soundtrack mix and export validation now accept project-owned asset IDs only. Paths are contained, symlinks and traversal are rejected, mix outputs are unique per request, and responses do not disclose server filesystem paths. Non-finite or oversized bed durations fail before synthetic audio is written. Export certification uses persisted asset metadata and the existing `genuine_motion_certified` gate. Technical validation is separate from commercial approval.

HTTP coverage: `tests/test_nova_creative_media_containment_http.py`.

## Constraints

No paid generation, credit purchase, credential rotation, merge, production deploy, LIVE payments, or customer publish.
