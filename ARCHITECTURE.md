# NOFRET Architecture

Status: **Phase 0 target architecture.** Nothing described here is implemented yet unless
`PROJECT_STATUS.md` says otherwise.

## 1. Overview

NOFRET turns guitar tutorials into structured, editable tablature that preserves the
instructor's actual arrangement. It is built as a **modular monolith** (one FastAPI
application, one Python codebase) plus **independently scalable Celery workers**, with a
Next.js web client.

```
                 ┌───────────────────────┐
  browser ──────▶│  Next.js web (Vercel) │── YouTube IFrame Player (embed only)
                 └──────────┬────────────┘
                            │ same-origin /api/* (rewrite/proxy), httpOnly session cookie
                 ┌──────────▼────────────┐
                 │   FastAPI API service │── YouTube Data API (search/metadata only)
                 └───┬─────────┬─────────┘
                     │         │ enqueue
          ┌──────────▼──┐  ┌───▼────────┐      ┌───────────────────────┐
          │ PostgreSQL  │  │   Redis    │◀────▶│ Celery workers        │
          │ (metadata,  │  │ (broker,   │      │  queue: default       │
          │  results)   │  │  cache,    │      │  queue: cpu (speech,  │
          └─────────────┘  │  rate lim) │      │    audio, reconcile)  │
                           └────────────┘      │  queue: gpu (vision,  │
          ┌──────────────────────────────┐     │    optional pitch)    │
          │ S3-compatible object storage │◀───▶└──────────┬────────────┘
          │ (uploads, derived audio,     │                │
          │  frames; signed URLs)        │      local models by default: faster-whisper,
          └──────────────────────────────┘      ollama, basic pitch, onnx detector
                                                (openai optional, never automatic)
```

## 2. Technology stack

| Layer | Choice |
|---|---|
| Web | Next.js (App Router), React, TypeScript, Tailwind CSS, shadcn/ui, TanStack Query, React Hook Form, Zod |
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async, asyncpg), Alembic |
| Jobs | Celery, Redis broker |
| Data | PostgreSQL 16, Redis 7, S3-compatible storage (MinIO locally, AWS S3 in production) |
| Speech | faster-whisper (local, timestamped) and Ollama (local LLM, schema-constrained JSON) validated with Pydantic. OpenAI is an optional provider, never required |
| Audio | ffmpeg, librosa, Spotify Basic Pitch, pretty_midi/mido, optional Demucs source separation |
| Vision | OpenCV, onnxruntime (local YOLO-format detector); Roboflow `guitar_detection-cnyil/3` evaluated as an optional hosted provider, not the default |
| Music | custom deterministic guitar engine, music21 for theory helpers |
| Tooling | uv (Python), pnpm workspaces (JS), ruff, mypy, pytest, ESLint, Prettier, Vitest, Playwright |
| Ops | Docker, Docker Compose, GitHub Actions, Sentry, OpenTelemetry, structured JSON logs |

Python is pinned to **3.12**: the scientific/ML dependencies (Basic Pitch, MediaPipe, ONNX
runtimes) lag behind new CPython releases, and the machine's default `python3` is 3.15.

**Local-first AI.** Every model sits behind a provider protocol (`backend/app/ai/`). Local
providers are the default, and no API key is needed for development. A missing local model
raises a clear `ProviderUnavailableError`. There is never a silent fallback to a paid API.
Details are in `AI_PIPELINE.md`.

### Proposed substitutions and clarifications (need sign-off before Phase 1)

1. **Analysis status model.** The spec suggests states `speech_processing`, `audio_processing`,
   `vision_processing`. Because those three pipelines run *in parallel*, a single analysis status
   cannot truthfully hold all three at once. Proposal: an analysis-level status
   (`pending → queued → preprocessing → analyzing → reconciling → validating →
   completed | completed_with_warnings | failed | cancelled`) plus a **per-pipeline status**
   (`pending | running | succeeded | failed | skipped | unavailable`) stored in a
   `pipeline_runs` table. The UI shows which pipelines are done and which are still running,
   which is what the spec asks for.
2. **Sessions instead of JWTs.** Server-side sessions (opaque random token in an httpOnly,
   Secure, SameSite=Lax cookie; only the SHA-256 hash stored in Postgres). These are revocable,
   so logout and account deletion actually work. Passwords hashed with Argon2id.
3. **Same-origin API.** The browser calls `/api/*` on the web origin, and Next.js rewrites it to
   the FastAPI service. This keeps cookies first-party between Vercel and AWS and simplifies CSRF and CORS.
   Mutating requests also carry a double-submit CSRF token.
4. **Shared TypeScript types** are generated from FastAPI's OpenAPI schema into
   `packages/api-types`, so the web app and a future Expo app share one contract.

## 3. Target directory structure

```
NOFRET/
├── apps/
│   └── web/                      # next.js app (mobile/expo app added in phase 14 as apps/mobile)
│       ├── src/app/              # routes: /, /search, /tutorials/[id], /analyses/[id], /tabs/[id], /library, /auth/*
│       ├── src/components/       # ui (shadcn), layout, tab-renderer/, video-player/
│       ├── src/lib/              # api client, query hooks, zod schemas, notation model
│       └── tests/                # vitest unit tests; e2e/ for playwright
├── packages/
│   └── api-types/                # generated from backend openapi
├── backend/
│   ├── pyproject.toml            # uv-managed
│   ├── alembic.ini
│   ├── alembic/versions/
│   ├── app/
│   │   ├── main.py               # app factory, middleware, routers
│   │   ├── core/                 # config, logging, errors, security, rate limiting, request ids
│   │   ├── db/                   # engine, session, base, mixins
│   │   ├── models/               # sqlalchemy models
│   │   ├── schemas/              # pydantic request/response models
│   │   ├── api/routes/           # thin routers: auth, songs, tutorials, analyses, tabs, library, uploads, health
│   │   ├── services/             # business logic: auth, library, analyses, tabs, media, search
│   │   ├── ai/                   # model inference only: provider protocols, registry, local + optional cloud providers
│   │   ├── media/                # ffprobe/ffmpeg probing, audio extraction, frame sampling
│   │   ├── integrations/         # youtube, s3 (each behind a protocol + dev mock)
│   │   ├── workers/              # celery app, task definitions, orchestration
│   │   ├── pipelines/
│   │   │   ├── preprocess/       # ffprobe validation, audio extraction, frame sampling
│   │   │   ├── speech/           # transcription, segmentation, structured extraction
│   │   │   ├── audio/            # preprocessing, basic pitch, onsets, chords, patterns
│   │   │   └── vision/           # guitar_detector, fretboard_detector, finger_detector, fret_detector,
│   │   │                         # capo_detector, geometry_estimator, finger_position_mapper, vision_pipeline
│   │   ├── ir/                   # versioned intermediate representation (pydantic)
│   │   ├── reconciliation/       # conflict detection, candidate ranking, confidence aggregation
│   │   ├── music/                # tuning, capo, pitch, fretboard mapping, chords, fingering, notation, serialization
│   │   └── tabs/                 # tab generation from reconciled ir
│   ├── tests/{unit,integration,fixtures}/
│   └── eval/                     # benchmark datasets (annotations only), metrics scripts, reports
├── infra/
│   ├── docker/                   # dockerfiles: api, worker-cpu, worker-gpu, web
│   └── aws/                      # deployment notes / iac (phase 13)
├── .github/workflows/            # ci
├── docker-compose.yml            # postgres, redis, minio, api, worker, web
└── *.md                          # project docs
```

The vision addendum suggests `backend/services/vision/`. Vision code goes under
`app/pipelines/vision/` with the same file names instead, so that `services/` only holds
request-facing business logic. ML pipeline code stays separate from it.

## 4. Backend layering rules

- **Routes** parse/validate input, resolve the current user, call one service, and return a schema.
  Routes contain no business logic.
- **Services** own business rules and authorization checks, and they operate on DB sessions passed in
  through dependency injection.
- **Integrations** wrap every external provider behind a `Protocol`. Each has a real
  implementation and a clearly labeled `Dev*Mock` implementation that is only selectable when
  `APP_ENV=development|test`. Mock output is tagged `source="dev_mock"` and is never presented
  as real AI output.
- **Pipelines** are pure-ish functions: media in, IR observations out. They don't touch HTTP and
  only write to the DB through a repository passed in.
- **Music engine** (`app/music`) is deterministic and dependency-light, with no I/O and no LLM calls.
  LLMs never emit tablature. They only extract statements from transcripts.

## 5. Data model (summary)

Full detail will live in `DATABASE.md` (Phase 2). Core entities: users, sessions, artists, songs,
tutorials (YouTube metadata only), media_assets (uploaded files in S3, with rights attestation and
retention date), analyses, pipeline_runs, analysis_jobs, transcript_segments, musical_observations,
audio_note_events, chord_events, vision_observations, user_corrections, reconciliation_results,
tuning_configurations, tab_arrangements, tab_sections, tab_measures, library_items,
processing_logs, audit_logs, usage_records.

Principles: UUID primary keys, FK constraints, explicit indexes, JSONB only for versioned IR
payloads and raw provider responses, media never stored in Postgres, and every result row records the
`model_name`, `model_version`, and `ir_schema_version` that produced it. Ownership is enforced
in the service layer, with every private query scoped by `owner_id`. Tutorials can have many
analyses, and analyses can produce many arrangements.

## 6. Analysis workflow

```
POST /analyses ──▶ validate rights + ownership + quotas
               ──▶ create analysis(pending) + job (idempotency key = user+media+options hash)
               ──▶ enqueue orchestrate(analysis_id) ; status=queued

worker: preprocess (ffprobe, duration/size limits, extract 16k mono wav + sampled frames to S3)
     ──▶ group( speech_task, audio_task, vision_task )   # each records its own pipeline_run
     ──▶ reconcile_task (runs when the group finishes, with whatever succeeded)
     ──▶ validate_task (music engine playability checks)
     ──▶ generate_tab_task ──▶ completed | completed_with_warnings | failed
```

- Pipeline tasks **never raise into the Celery chord**. They catch errors, record
  `pipeline_runs.status=failed` with a sanitized error, and return. A raised exception inside a
  chord header would block the callback and turn one failed pipeline into a failed analysis.
- Reconciliation requires at least one of speech or audio to succeed. If vision is missing, the
  result is `completed_with_warnings`.
- State transitions go through one `transition(analysis, new_state)` function that
  validates the move against an allowed-transition table, using a row lock (`SELECT ... FOR UPDATE`).
- Idempotency: every task checks the current state before doing work, and results are upserted
  by `(analysis_id, pipeline, attempt)`.
- Celery settings: `acks_late=True`, `task_reject_on_worker_lost=True`, per-task soft and hard
  time limits, bounded retries with exponential backoff for transient provider errors only.
- Cancellation sets `cancelled` and revokes outstanding tasks. Workers check for cancellation
  between stages.
- A periodic sweeper fails jobs stuck past their expiration and deletes expired media.

## 7. AI architecture

### 7.1 Three independent pipelines

| Pipeline | Input | Output (IR observations) | Source tags |
|---|---|---|---|
| Speech | extracted audio | transcript segments (verbatim, timestamped), extracted instructions with evidence span | `transcript_explicit`, `transcript_inferred` |
| Audio | extracted audio (optionally source-separated) | note events (pitch, onset, offset, amplitude, model score), chord estimates, onsets, tempo, repeated patterns | `audio_detected` |
| Vision | sampled frames | raw detections (kept separately) + inferred finger/string/fret positions with model and geometry confidence, pressing vs. hovering | `vision_detected` |

Additional sources: `music_theory_inferred` (engine) and `user_corrected` (editor).

### 7.2 Speech extraction rules

- Transcription returns segments with start/end times. The original transcript is stored verbatim.
- Extraction uses a strict Pydantic schema sent to the configured LLM (Ollama by default) as a JSON schema. The output is re-validated
  locally and retried on invalid JSON a bounded number of times, then the run is marked failed.
- Every instruction must cite `segment_id` plus the quoted evidence text. If the quoted text cannot
  be found in that segment, the instruction is rejected.
- Unknown is a first-class value. With no stated tuning, the default is standard tuning,
  marked `assumed_default`, not `transcript_explicit`. Capo is never assumed.
- String references are normalized deterministically: "high E" means string 1, "low E" means
  string 6, and "third string" means string 3. Ambiguous references such as "top string" are
  stored as ambiguous with both readings.
- LLM self-reported confidence is stored for diagnostics only and is never used as a correctness score.

### 7.3 Intermediate representation (IR)

A versioned Pydantic model (`ir_schema_version`, semver) stored per analysis. It contains
the video/analysis ids, observations (each with `source`, `t_start`, `t_end`, `evidence`,
`score`, `model_ref`), musical events, candidate sets (tuning, capo, chord, fingering),
conflicts, and per-pipeline status. Readers must accept all prior minor versions, and breaking
changes bump the major version with a migration function.

### 7.4 Reconciliation

1. Resolve a tuning and capo timeline from transcript-explicit statements. The last caught
   statement stays in effect until a later statement changes it. Audio pitch-range evidence
   (for example, notes below E2) can flag a window, and later vision capo detections can join
   the same timeline. Audio and vision do not silently overwrite a spoken instruction.
2. For each time window, map audio note events to all playable (string, fret) candidates with
   the music engine.
3. Score candidates with weighted features: agreement with vision positions only when a frame
   is marked suitable and has a string and fret, agreement with stated chord shapes or finger
   placements, hand-span feasibility, continuity with neighbors, and open-string usage
   consistent with the stated tuning. Uncertain vision stays listed and unused.
4. Choose the best path through each phrase with a Viterbi/dynamic-programming pass, so fingering
   is optimized over sequences rather than per note.
5. Record every conflict, such as "transcript says capo 2, audio implies capo 0", with all evidence
   and keep it. Low-margin decisions get marked `needs_review`.
6. Confidence is an aggregate of measurable signals (model scores, cross-source agreement, margin
   between the top two candidates). It is reported as uncalibrated until Phase 12 calibrates it
   against the benchmark.

### 7.5 Music engine

- Tuning is a tuple of six MIDI pitches indexed by string number (1 = highest pitch, 6 = lowest).
  Presets: standard, Drop D, DADGAD, Open D, Open G, half-step down, whole-step down, plus custom.
- Capo: `sounding_pitch = open_pitch[string] + capo + relative_fret`. Tab frets are stored
  **relative to the capo**, and both relative fret and sounding pitch are persisted. The capo
  offset is applied in exactly one function, which is unit-tested against double application.
- Note-to-fret mapping respects the fret range (configurable, default 0–22 above the capo).
- Fingering cost model: fret span, finger count, barre detection, position shifts, and open strings.
  It is weighted by instructor evidence, so it reconstructs the instructor's arrangement rather
  than picking the easiest fingering.
- Notation model: sections → measures → beats → notes (string, fret, duration, techniques:
  hammer-on, pull-off, slide, bend, mute, harmonic, palm mute), plus chord diagrams and
  strum/pick patterns. It is serialized as versioned JSON and rendered only by the frontend.

## 8. Media rights model

- YouTube is used **only** for discovery (Data API) and playback (IFrame Player). The backend never
  downloads, scrapes, or extracts YouTube audio or video.
- AI analysis runs only on **media the user uploads and attests they have the right to process**,
  or on creator-authorized and licensed sources added later through explicit integrations.
- An upload can be linked to a YouTube tutorial for side-by-side playback and timestamp sync.
  The user is told that timestamps align only if their recording matches the video.
- Uploads go directly to S3 via a presigned POST, with size limits enforced by the policy. They
  are then validated server-side (ffprobe container/codec sniffing, duration limit, magic bytes)
  before any processing.
- Retention: derived intermediates (wav, frames) are deleted after analysis. Original uploads are
  deleted after `MEDIA_RETENTION_DAYS` unless the user keeps them, and on user request or account deletion.

## 9. Security (summary)

Detailed threat model in `SECURITY.md` (Phase 2/12). Key controls: Argon2id, revocable
server-side sessions, CSRF double-submit, strict CORS allowlist, ownership checks in services,
Redis-backed rate limits on auth and analysis endpoints, per-user quotas, presigned URLs with
short TTLs, upload validation in isolated workers that never execute content, secrets only in
environment variables, log redaction, and audit logs for auth and deletion events.

## 10. Observability and cost

Structured JSON logs with `request_id` and `job_id`, OpenTelemetry traces across API → Celery,
Sentry for errors, and metrics for API latency, queue depth, per-stage durations, and model
execution time. A `usage_records` table tracks provider calls (audio seconds, tokens, inference
calls, estimated cost) per user and analysis, and per-user limits are enforced against it.
Transcription and extraction results are cached by content hash **within the owning user's
scope only**.

## 11. Deployment shape

Local: Docker Compose (postgres, redis, minio, api, worker-cpu, web). An optional `worker-gpu`
profile is added later.
Production: Vercel (web); AWS ECS Fargate (api, cpu workers), GPU workers on EC2/ECS GPU capacity
added only when vision or pitch workloads need it; RDS PostgreSQL; ElastiCache Redis; S3. No
Kubernetes or microservices until load justifies them.
