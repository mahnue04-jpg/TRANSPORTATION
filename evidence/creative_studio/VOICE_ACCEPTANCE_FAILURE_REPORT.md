# Voice Acceptance Failure — Corrective Report

**Paid video / lip-sync: STOPPED** until owner approves voice quality.  
**LIVE payments: OFF.** **Spend this phase: $0.00.**

## Why prior “100% coverage” was invalid

Word-coverage compared the **TTS input** `spoken_script` (after mapping “AM ih core” → AMICOR) to the display script. That proves the synthesizer was *asked* to say the words — **not** that the audio is natural or correctly heard.

Independent **Vosk ASR** of the rejected WAVs heard forms like “my age core” / “my core” / “mediate”, missing intelligible AMICOR and getamicor.com. Timestamps were proportional estimates, not ASR.

## Decisions
- **Preferred starting point:** AM ih core (owner final approval still required)
- **Rejected:** AH-mih-kor (do not synthesize for new work)
- TTS rendering for AM ih core intent now uses **“Ammicor”** so Edge Neural produces closer “am a core” (ASR), while captions stay **AMICOR**

## Controls added
- Speaking rate, pitch, sentence-pause setting, emphasis term list (SSML path disabled after Edge read tags aloud)
- Owner-recorded pronunciation reference upload API
- Reusable voice profile template for commercials / movies / cartoons / drama (pending approval)

## Three continuous voice-only auditions (same script)
1. Jenny Neural +8%  
2. Aria Neural +4%  
3. Jenny Neural +0%  

No five-second cuts. No repeated sentences. ASR notes attached — **not** acceptance.

## Owner actions
Listen to the three gallery players, confirm AMICOR Nova + getamicor.com, approve one profile.  
Only then authorize paid sync proofs.
