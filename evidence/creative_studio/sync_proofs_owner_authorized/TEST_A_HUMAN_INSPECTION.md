# Test A — Human AV inspection

**Verdict: FAIL — do not proceed to Test B**

## Spend
- Booked: **$0.014** (one Kling lipsync unit)
- Remaining of $0.60 auth: **$0.586** (held; no further paid jobs)

## Checks
- Video: `test_a_still_presenter_lipsync.mp4` (~4.5s), Genova identity preserved, standing still (no walk)
- Audio continuous with Jenny +8% / AM ih core master
- Captions script retains AMICOR Nova / getamicor.com in SRT source
- Vosk ASR: `meet am a core nova this academic or dot com today`
- Mouth-region frame diffs ~2–4/255 — insufficient phoneme-level articulation evidence

## Defect to investigate
Kling lipsync on a smiling full-body still plate produces limited mouth shape change while audio plays. Next engineering pass should evaluate medium/close talking-head crops, alternate stills with neutral mouth, or avatar path — only after owner re-authorization.
