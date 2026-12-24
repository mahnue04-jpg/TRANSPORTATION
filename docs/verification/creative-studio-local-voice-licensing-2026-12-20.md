# Creative Studio local voice licensing

Date: 2026-12-20

This note records the licenses reviewed for local narration. It is not legal advice.

## Engine

| Component | Version used | License | Evidence |
| --- | --- | --- | --- |
| Piper CLI | rhasspy/piper 2023.11.14-2 | MIT | https://github.com/rhasspy/piper/blob/master/LICENSE.md |
| Current Piper packages | piper-tts 1.9.x / piper1-gpl | GPL-3.0-or-later | Not used |

The archived MIT engine is the only Piper build selected for this studio path.

## Voice models

| Voice | Role | Dataset | License | Evidence |
| --- | --- | --- | --- | --- |
| en_US-ljspeech-medium | Female | LJ Speech Dataset, trained from scratch | Public domain | https://keithito.com/LJ-Speech-Dataset/ and the model card |
| en_US-norman-medium | Male | LibriVox recordings, trained from scratch | Public domain | Norman model card |

Public-domain dataset terms place no commercial-use restriction on those recordings. The Piper project states that it grants no separate license over voice weights. Rights come from the training data and the trainer.

## Bundled dependencies in the Piper release

| Component | Role | License | Notes |
| --- | --- | --- | --- |
| espeak-ng and libespeak-ng | Phonemizer bundled with the Piper release | GPL-3.0 | https://github.com/espeak-ng/espeak-ng/blob/master/COPYING |
| ONNX Runtime 1.14.1 | Model inference | MIT | https://github.com/microsoft/onnxruntime/blob/v1.14.1/LICENSE |
| piper-phonemize | Phoneme conversion shipped with the release | Follows the archived Piper release; confirm before redistributing the bundle | Bundled beside the MIT Piper binary |

## What is cleared for review

The female and male narration samples are generated locally from the public-domain voices. Captions keep the spelling AMICOR. Speech uses the respelling Ah-mih-kor, which this Piper build phonemizes as AH-mih-kor.

## What stays blocked

- Redistributing the Piper bundle, including GPL-3.0 espeak-ng, needs a separate license review.
- edge-tts, Lessac voices, Amy, and HFC Female remain uncleared.
- Paid video generation stays blocked until the owner approves the voice sample, a full-body reference exists, pricing is confirmed, and spending is explicitly authorized.
