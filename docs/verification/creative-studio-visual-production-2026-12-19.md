# AMICOR Creative Studio — visual production batch (2026-12-19)

**Branch:** `cursor/creative-studio-production-batch-ec40`  
**Preserved checkpoints:** PR #726 `08620e7f`, PR #727 containment `77e2668e`

## Security first

- Preview job polling no longer reports lip sync for local walking/preview assemble.
- Authenticated asset download rejects symlinked studio media.
- Soundtrack mix persists a project-owned audio asset and returns an authenticated download URL.
- Image edit/restore now uses the same owned-media containment checks.

## Reused workflow

Existing adapters and UI remain the generation path:

- OpenAI image adapter for photorealistic and cartoon prompt-to-image, live flag OFF
- Storyboard scene planner with character identity lock
- fal Kling v3 image-to-video and lipsync adapters, live flags OFF
- Two-character drama planner with identity keys, preview-only
- Free edge-tts narration, captions, soundtrack ducking, 15/30/60 preview assemble
- Authenticated project file download

Unified customer route: `POST /api/nova/creative/projects/{project_id}/visual-production`  
Sandbox status: `GET /api/nova/creative/visual-production/status` and Enterprise `/enterprise-status`

Still previews and blocked provider results are not labeled as genuine generation.

## Constraints

No paid generation, credit purchase, credential rotation, merge, production deploy, LIVE payments, or customer publish.
