# NOFRET AI Pipeline

The pipeline runs on **free, locally hosted models by default**. No API key is needed for
local development. Cloud providers (OpenAI) are optional, and they are only used when you
explicitly select them.

## 1. Components

| Stage | Default (local, free) | Optional cloud | Code |
|---|---|---|---|
| Speech transcription | faster-whisper (CTranslate2, int8 on CPU) | OpenAI transcription | `app/ai/providers/faster_whisper_transcriber.py` |
| Instruction extraction | Ollama, schema-constrained JSON, validated with Pydantic | OpenAI structured outputs | `app/ai/providers/ollama_llm.py`, `app/pipelines/speech/` |
| Tuning/capo rules | deterministic regex extraction (always runs, no model) | none | `app/pipelines/speech/rules.py` |
| Note detection | Spotify Basic Pitch, bundled ONNX model via onnxruntime | none | `app/ai/providers/basic_pitch_notes.py` |
| Tempo, beats, chords, onsets, patterns | librosa plus repeated pitch n-grams | none | `app/pipelines/audio/` |
| Vision detection | local ONNX YOLO weights you supply (`VISION_MODEL_PATH`) | Roboflow hosted inference, only if `VISION_PROVIDER=roboflow` | `app/ai/providers/onnx_yolo_detector.py`, `app/pipelines/vision/` |
| Music engine | NOFRET Python code (tuning, capo, fret mapping, chords, diagrams, fingering, tab) | none | `app/music/` |
| Reconciliation | deterministic merge of speech, audio, vision, theory, and user corrections | none | `app/pipelines/reconciliation/` |

### Provider architecture

- `app/ai/interfaces.py` defines the protocols: `SpeechTranscriber`, `JsonLLM`,
  `NoteTranscriber`, `ObjectDetector`. Pipelines depend only on these.
- `app/ai/registry.py` builds exactly the provider named in settings. **There is no automatic
  fallback.** If the selected local model is missing, it raises `ProviderUnavailableError` with
  the fix (for example "run `ollama pull qwen2.5:7b-instruct`"). The analysis records that pipeline as
  `unavailable`, and it never re-routes the work to a paid API.
- The `openai` Python package is an optional extra (`uv sync --extra openai`). Selecting OpenAI
  without `OPENAI_API_KEY` raises `ProviderUnavailableError`.
- Schema validation and retries live in one place (`app/ai/structured.py`) and are shared by
  every LLM provider.

### Guarantees against invented output

- The LLM never produces tablature. It only reports statements, with a `segment_id` and a quote.
- Each quote must appear in the cited transcript segment (or a neighbouring segment).
  Instructions that fail the check are rejected and listed in `rejected_extractions`.
- Type checks: a capo instruction must contain the word "capo" and a fret, a chord
  instruction must name a chord, and so on. Value fields that don't belong to the instruction type
  are discarded.
- String references are converted to string numbers by deterministic code
  (`normalize.py`), never by the model. Ambiguous phrases ("top string", "D string" in DADGAD)
  stay marked as ambiguous.
- With no stated tuning, standard tuning is used and labeled `assumed_default`. A capo is never
  inferred: without one stated, capo status is `not_stated`.
- Tuning and capo are resolved as a timeline. Each caught statement starts a stretch, and that
  setup is carried forward until a later statement changes it. A missed statement never invents
  a change. The analysis page shows each stretch as `stated`, `carried`, `assumed_default`, or
  `not_stated`.
- Measures with low note scores, or that overlap instructor speech, are marked `needs_review`.

## 2. Hardware requirements

Verified on an Apple M4 with 24 GB RAM and no discrete GPU. Everything runs on the CPU.

| Model | Disk | RAM while running (approx.) | Notes |
|---|---|---|---|
| faster-whisper `base.en` | 145 MB | ~0.5 GB | fastest; English only |
| faster-whisper `small` (default) | ~480 MB | ~1 GB | better accuracy, multilingual |
| Ollama `qwen2.5:3b-instruct` | 1.9 GB | ~3 GB | smaller alternative; misses some instructions |
| Ollama `qwen2.5:7b-instruct` (default) | 4.7 GB | ~6 GB | verified on the real tutorial transcript |
| Basic Pitch ONNX | bundled (~1 MB) | ~0.3 GB plus about 4 bytes per audio sample | |

Minimum practical setup: 8 GB RAM with `base.en` and a 3B model. Recommended: 16 GB+ RAM
and about 8 GB of free disk for `small` plus a 7B model.

Measured on a real 22-minute, 1080p, 548 MB tutorial (M4, `base.en`, `qwen2.5:3b-instruct`):
about 10 minutes end to end, with a peak of about 2.2 GB of resident memory. Roughly 5.5 minutes
is transcription and audio analysis; the rest is LLM extraction.

LLM extraction on that same transcript, after the keyword prefilter and compact output schema
(`qwen2.5:7b-instruct`, 202 of 310 segments, 8 chunks): **11.4 minutes**, 31 instructions kept,
23 rejected by the grounding checks, **0 chunks truncated**. The earlier 7B filtered run, before
the compact schema, took 15.2 minutes and lost 3 chunks to the 2,048-token output cap. A full
`nofret analyze` with 7B was not re-timed after this change.

The prefilter and model files stay on disk between runs (Whisper cache, Ollama models, the
Python environment). Memory used during a run is released when the process exits. Ollama keeps
a loaded model in RAM for about 5 minutes after the last request (`OLLAMA_KEEP_ALIVE`). Temporary
WAV files are deleted automatically.

## 3. Installation

```bash
# system tools (macos)
brew install ffmpeg ollama

# python dependencies (python 3.12, managed by uv)
cd backend
uv sync

# speech model (downloaded once into ~/.cache/huggingface)
uv run nofret models pull                     # uses WHISPER_MODEL (default: small)
WHISPER_MODEL=base.en uv run nofret models pull

# local llm
ollama serve &                                # or: brew services start ollama
ollama pull qwen2.5:7b-instruct               # default; needs ~4.7 GB of disk
# smaller alternative:
ollama pull qwen2.5:3b-instruct               # then set OLLAMA_MODEL=qwen2.5:3b-instruct
```

Basic Pitch needs no download, because its ONNX model ships inside the package.

TensorFlow and CoreML are deliberately excluded (`[tool.uv] override-dependencies` in
`backend/pyproject.toml`). Basic Pitch 0.4 pins TensorFlow ≤ 2.15, which has no Python 3.12
builds, and ONNX gives one backend on macOS and Linux.

## 4. Configuration

All settings are environment variables (see `.env.example`). The defaults are local:

| Variable | Default | Meaning |
|---|---|---|
| `SPEECH_PROVIDER` | `faster_whisper` | or `openai` (paid, optional) |
| `WHISPER_MODEL` | `small` | any faster-whisper size: `tiny`, `base.en`, `small`, `medium`, ... |
| `WHISPER_DEVICE` / `WHISPER_COMPUTE_TYPE` | `cpu` / `int8` | |
| `WHISPER_ALLOW_DOWNLOAD` | `true` | set `false` to require a pre-downloaded model |
| `LLM_PROVIDER` | `ollama` | `ollama`, `openai` (paid, optional), or `none` (rules only) |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | |
| `OLLAMA_MODEL` | `qwen2.5:7b-instruct` | |
| `OLLAMA_TIMEOUT_SECONDS` | `180` | client timeout for one Ollama generation |
| `OLLAMA_NUM_PREDICT` | `2048` | output token cap; hitting it fails that transcript chunk |
| `LLM_CHUNK_MAX_CHARS` | `2500` | transcript characters sent in one LLM call |
| `LLM_PREFILTER` | `true` | send only musically relevant segments to the LLM |
| `AUDIO_SAMPLE_RATE` | `22050` | wav sample rate for note transcription |
| `AUDIO_CHUNK_SECONDS` | `20` | basic pitch chunk length for long recordings |
| `AUDIO_CHUNK_OVERLAP_SECONDS` | `0.5` | overlap used to stitch chunked notes |
| `VISION_PROVIDER` | `onnx_yolo` | `none`, or `roboflow` (hosted, explicit only) |
| `VISION_MODEL_PATH` | unset | local `.onnx` file; without it, vision is reported `unavailable` |
| `VISION_CLASS_NAMES` | `dot,finger,fret,fretboard` | must match the model's class order |
| `ROBOFLOW_API_KEY` | unset | only read when `VISION_PROVIDER=roboflow` |
| `ROBOFLOW_MODEL_ID` | `guitar_detection-cnyil/3` | hosted model id |
| `OPENAI_API_KEY` | unset | only read when a provider is set to `openai` |

## 5. Running

```bash
cd backend
uv run nofret doctor                          # checks ffmpeg, whisper, ollama, basic pitch, vision
uv run nofret analyze /path/to/recording.mp4 --out analysis.json
uv run nofret analyze lesson.wav --no-vision  # audio-only input
```

`analyze` prints each pipeline's status, the resolved tuning and capo with their provenance, the
setup timeline, conflicts, warnings, and a plain-text tab preview. The JSON output is the full
versioned intermediate representation (`ir_schema_version`).

Only analyze media you have the rights to process, such as your own recordings or creator-authorized
files. Keep test media outside the repository, or in `tmp/`, which is gitignored.

## 6. Tests

```bash
uv run pytest                                  # unit tests; no models, no keys, no network
uv run pytest -m "local_models and not ollama" # real faster-whisper + basic pitch
uv run pytest -m ollama                        # also needs ollama running with the test model
```

`tests/conftest.py` removes every `*_API_KEY`/`OPENAI*` variable and blocks all socket connections
except localhost for **every** test. Any accidental call to a cloud API fails the test.
The local-model tests generate their own speech with macOS `say` and synthesize plucked tones,
so no media is committed. Override models with `NOFRET_TEST_WHISPER_MODEL` and
`NOFRET_TEST_OLLAMA_MODEL`.

## 7. Known limitations

- **Speech is detected as notes.** Basic Pitch picks up voice harmonics. Measures that overlap
  speech are flagged for review, but they aren't filtered yet. Source separation (Demucs) and
  speech-aware filtering are still to do.
- **LLMs still over-generate.** On the 7B compact extraction, 23 of 54 proposed items were
  rejected, mostly because a fret number was not in the quote. The 31 kept items still include
  weak ones, such as a picking pattern recorded as "one, two" or "finger couldn't".
- **LLMs miss instructions.** The 7B model did not extract "Without the capo, but we are gonna
  be in the alternate tuning". That segment mentions capo and tuning, so the prefilter keeps it.
  The rule-based
  extractor still catches no-capo and tuning statements.
- **Compact output.** The model is asked for one object shape per instruction type, with only
  the keys that type uses. List and string lengths are bounded, and each chunk returns at most
  12 items, so the decoder cannot loop until the token cap.
- **Vision stays independent evidence.** Frames are sampled and run through the selected
  detector. Geometry estimates fret order and six uncertain string lanes. Finger boxes are
  mapped to a lane and a visible fret space when the landmarks are usable. String numbers,
  absolute frets, and pressing versus hovering stay unset. `suitable_for_tab` is always false,
  so vision never generates tab. Reconciliation keeps those frames and does not use them to
  choose frets.
- **Reconciliation keeps disagreements.** Speech, audio, vision, theory candidates, and any
  user corrections are written into one versioned record. A conflict is stored with its
  sources. Missing evidence is listed. Confidence is an uncalibrated mix of note score,
  candidate margin, and source agreement.
- **The candidate Roboflow model has no capo class.** Classes are `dot`, `finger`, `fret`,
  and `fretboard`. A visible capo is not turned into a capo observation. Dataset license
  CC BY 4.0 covers the images, not automatically the trained weights. Version 3 lists
  YOLOv11 / YOLOv5 exports, which are typically AGPL-3.0 unless a separate commercial license
  applies. NOFRET does not bundle those weights. Hosted inference is metered and runs only
  when `VISION_PROVIDER=roboflow`. A missing local model never falls back to Roboflow.
- **Unseen tutorial frames were weaker than a studio guitar photo.** On eight frames from an
  authorized lesson, the hosted model returned fret boxes on most frames and returned no
  fretboard, finger, dot, or capo boxes. A public Universe sample did return fretboard, frets,
  and fingers. Those counts are measurements, not an accuracy claim.
- **Chord estimation** uses major/minor triad templates only.
- **Time signature** is assumed to be 4/4, and measures come from librosa beat tracking.
- **Confidence values** are raw model scores and are uncalibrated. First onset/pitch metrics
  live in `backend/eval/note_metrics.py`. They are not an accuracy claim, and no licensed
  benchmark audio is committed.
- Repeated pitch patterns are detected from the main note line. Technique detection
  (hammer-ons, slides, and so on) is not implemented. Source separation is not implemented.
