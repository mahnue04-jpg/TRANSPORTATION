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

## Local presenter engine

`DESKTOP-T5MSVS1` was reached through the already connected Windows worker. Nothing was installed, downloaded, or generated on that machine.

- Host: Surface Laptop Studio, Windows 11 Home build 26300, Intel Core i5-11300H.
- Graphics: Intel Iris Xe only. `dxdiag` reported 128 MB dedicated memory and 8098 MB shared memory. `nvidia-smi`, `nvcc`, and CUDA DLLs are absent. Free adapter memory could not be measured.
- Memory: 16983347200 bytes physical RAM. Final free reading was 2266736 KB.
- Storage: C: is the only fixed drive, 254468419584 bytes total and 5777633280 bytes free on the final read.
- Runtimes: PATH `python` 3.13.0 imports numpy 2.4.4 and PIL 12.3.0. torch, torchvision, onnxruntime, cv2, mediapipe, whisper, diffusers, and transformers do not import. `ffmpeg` and `ffprobe` are not on PATH. CapCut has an off-PATH ffmpeg 20.5.0 with ffprobe disabled.
- DirectML.dll loads. No Wav2Lip, SadTalker, LivePortrait, MuseTalk, or LatentSync checkpoints were found. Piper and `en_US-ljspeech-medium.onnx` were absent from the searched local checkouts.

A continuous 15-second Crystal performance cannot be generated on this workstation without paid services. The machine has no CUDA device, the presenter runtimes and checkpoints are absent, and free disk is about 5.38 GiB. CPU generation was not repeated.

License notes used for the compatibility decision:

- Wav2Lip open-source weights prohibit commercial use because they were trained on LRS2. The hosted commercial API is a paid service and was not used.
- LivePortrait code is MIT, but its InsightFace detection models are non-commercial unless replaced.
- MuseTalk code and weights are described by the maintainers as commercially usable, with HDTF training-data questions directed to that dataset's maintainers. The published minimum test GPU is an NVIDIA RTX 3050 Ti with 4 GB VRAM.
- LatentSync is Apache 2.0. The repository states minimum inference VRAM of 8 GB for version 1.5 and 18 GB for version 1.6.
- SadTalker is Apache 2.0 except for listed third-party components, which still need a separate review.

The reusable planner in `presenter_engine.py` supports 15, 30, and 60 seconds, requires narration first, forbids pose restart, and keeps paid generation disabled. The completed 10.818-second narration was reused for the 15-second plan, which leaves a 4.182-second closing hold. Generation stays blocked.

## Intel runtime check

A second read-only check on `DESKTOP-T5MSVS1` found no installed Intel inference runtime that can generate Crystal's continuous performance.

- Latest free RAM: 2118244 KiB. Latest free space on C:: 5714583552 bytes.
- Python 3.13.0 and 3.14.4 do not import openvino, onnxruntime, onnxruntime-directml, torch, or intel_extension_for_pytorch.
- `openvino`, `benchmark_app`, `sycl-ls`, and `clinfo` are absent.
- DirectML.dll 1.15.6, OpenCL.dll 3.0.6.0, and ze_loader.dll 1.24.0 load. nvcuda.dll does not.
- No OpenCL or Level Zero device-listing tool is installed, so devices were not enumerated.
- OpenVINO is Apache 2.0 and can run models on Intel CPU and integrated GPU, but it is not installed, and MuseTalk, LatentSync, and LivePortrait do not ship an OpenVINO or DirectML pipeline.
- LatentSync inference hard-codes CUDA. MuseTalk's official script falls back to CPU only when CUDA is absent; that path is not a verified continuous presenter generator, and the weights are not installed. MuseTalk also needs an existing source performance before lip sync.
- `request_continuous_performance` refuses Kling, FAL, Wav2Lip, MuseTalk, LatentSync, LivePortrait, and local generation. Each refusal reports `paid_credits_consumed` 0 and `network_called` false.
- The 10.818-second narration sync plan marks four internal pauses and the 4.182-second closing hold as mouth-closed windows. Lip sync remains unverified.

## Customer workflow

The shared production platform now stores commercial duration, saves script and storyboard edits, and records preview approval or revision without marking a presenter commercial complete. Commercial results stay `preview_only` and `presenter_commercial_complete` false. The Creative Studio page shows that Crystal continuous presenter generation is blocked.

An authenticated local run created a 15-second commercial project, saved the script and storyboard, produced a 15.0-second preview, downloaded it, approved the preview, and returned the same job for a repeated idempotency key. Paid generation stayed false. Enterprise reporting lists checkout orders without counting simulated payments as revenue. Stripe TEST credentials remain absent, so checkout stays on the existing simulated path. LIVE stays disabled.

Offline quality checks on the preserved 15-second commercial found 171 held-frame transitions, abrupt cuts at 5.0 seconds and 9.967 seconds, and internal silences longer than 0.8 seconds at 3.249–5.004 seconds and 8.239–9.965 seconds. A trailing silence that runs to the end is treated as the planned closing hold. Lip sync remains unverified. The preserved checksums were not rewritten. Owner playback of a corrected commercial was not produced because continuous presenter generation is not feasible on the available hardware.
