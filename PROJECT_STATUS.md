# NOFRET Project Status

Last updated: 2026-12-28
Current phase: **Phase 8 reconciliation is in place. Speech, audio, vision, theory, and user corrections share one versioned record. Tabs are stored, not rendered yet.**

Out-of-order work: parts of Phases 4–8 exist as a local command-line prototype. Phases 1–2 added the web/API foundation and accounts. Phase 3 adds YouTube discovery, metadata storage, embeds, and rights-attested uploads. Phase 4 persists timestamped transcripts and grounded instructions from authorized uploads. Phase 5 persists audio analysis from those same uploads. Phase 6 finishes the deterministic music engine used to turn notes into frets.

## Phase tracker

| Phase | Name | Status |
|---|---|---|
| 0 | Repository audit and technical planning | done (pending review) |
| 1 | Application foundation | done |
| 2 | Database, authentication, user management | done: register, login, sessions, library ownership |
| 3 | Song search and tutorial discovery | done: youtube search, metadata storage, embeds, authorized uploads |
| 4 | Speech transcription and instruction extraction | done: ffmpeg preprocess, local timestamped transcription, grounded extraction, persistence |
| 5 | Audio analysis and note transcription | done: chunked basic pitch, librosa onsets/tempo/chords, pattern detection, first onset metrics, web persistence |
| 6 | Guitar music engine | done: tunings, capo, mapping, chords, fingering dp, diagrams, patterns, beats, json serialization |
| 7 | Computer vision analysis | done: model evaluation, geometry, uncertain finger maps, tracking, persistence; not used for tab |
| 8 | Multimodal reconciliation | done: shared ir, provenance, kept conflicts, candidate ranking, uncalibrated confidence, playability checks; vision still not used to choose frets |
| 9 | Tab generation and rendering | not started |
| 10 | Video synchronization and tab editing | not started |
| 11 | Complete product experience | not started |
| 12 | Testing, optimization, security | not started |
| 13 | Production deployment | not started |
| 14 | Scalability and mobile architecture | not started |

## Phase 8 multimodal reconciliation (2026-12-28)

**Verified (actually run):**
- 191 unit tests pass, including shared-record provenance, kept chord conflicts, missing vision,
  uncertain vision that does not change chosen frets, user capo overlay that keeps the spoken
  statement, missing audio, low-score review marks, and playability validation.
- 19 integration tests pass. A wav analysis stores a reconciliation result with a playable
  arrangement, `vision_used_for_ranking` false, and a succeeded `reconcile` pipeline. A video
  analysis keeps uncertain vision frames and still does not use them to choose frets. Another
  user asking for `/analyses/{id}/reconciliation` gets 404. ruff, mypy, web lint, typecheck, and
  `next build` are clean. Apply `0007_reconciliation` after pulling this phase.
- A signed-in user uploaded a 2-second wav. Speech, audio, and reconcile succeeded. Vision was
  skipped. The analysis page shows uncalibrated confidence, missing-evidence notes, playability
  success, and that tabs are not rendered yet. Logged-out
  `GET /analyses/{id}/reconciliation` returns 401.
- Vision stays out of fret choice while string numbers and absolute frets are unset. User
  corrections can be stored and applied later; the editor is still Phase 10.

## Phase 7 computer vision (2026-12-25)

**Verified (actually run):**
- Roboflow `guitar_detection-cnyil/3` is available. The version API reports mAP@50 78.19,
  precision 89.18, recall 72.77. Classes are `dot`, `finger`, `fret`, `fretboard`. There is no
  capo class. Source project counts: 63 images, boxes `fret` 1378, `dot` 370, `finger` 242,
  `fretboard` 50. Version 3 lists 151 images, split 132/13/6, and exports `yolov11` and
  `yolov5pytorch`.
- Dataset license CC BY 4.0 does not by itself license the trained weights. Version 3 is a
  YOLO-family export and is treated as AGPL-3.0 unless a separate commercial license applies.
  Weights are not bundled. Default vision stays local ONNX with a user-supplied path.
- Hosted inference was used only for evaluation. On 12 frames, mean latency was 1038 ms,
  including a 9047 ms first call. Later calls were about 160–680 ms. Three blank generated
  frames returned no boxes. A public Universe guitar photo returned 1 fretboard, 17 frets, and
  4 fingers. Eight frames from the authorized tutorial returned frets on 7 frames and returned
  no fretboard, finger, dot, or capo boxes. A capo was visible in several of those frames and
  was not detected. These counts are not an accuracy claim.
- 183 unit tests pass. 19 integration tests pass, including video persistence of uncertain
  vision observations and a 404 for another user's `/analyses/{id}/vision`. ruff, mypy, web
  lint, typecheck, and `next build` are clean. Apply `0006_vision` after pulling this phase.
- A signed-in user uploaded a 3-second authorized tutorial clip. Speech and audio succeeded.
  Vision was `unavailable` because no local ONNX weights are configured, and the analysis still
  completed with warnings. The analysis page shows the vision section and states that
  observations are not used to generate tab. Hosted Roboflow was not selected automatically.

## Tuning and capo timeline (2026-12-25)

**Verified (actually run):**
- 171 unit tests pass, including the real-lesson pattern: capo 1, then "Without the capo", then
  capo 1 again. Notes after the no-capo statement map with capo 0. ruff and mypy are clean.
- 18 integration tests pass. `GET /analyses/{id}/setup` returns the timeline from stored
  instructions, so an existing analysis can be reread without a new transcription pass.
- Rebuilding the timeline from the saved 22-minute tutorial instructions yields open D with
  capo 1 from 12.9s, no capo from 42.6s, then capo 1 from 99.0s. The earlier majority vote
  that applied capo 1 to the whole lesson is gone.
- The web analysis page shows the setup timeline. Saved tab rendering is still later work.

## Phase 6 guitar music engine (2026-12-25)

**Verified (actually run):**
- 163 unit tests pass. Music-engine tests cover pitch, tunings, capo mapping, chords, fingering,
  chord diagrams, strum/pick patterns, beat grouping, and json round-trips, including loading
  the prior `0.1.0` tab schema.
- The engine stays deterministic: same notes and tuning produce the same frets. Capo offsets
  are applied in one place, and tab frets stay relative to the capo.
- Suggested C diagrams in standard tuning include the open `x32010` shape, ranked with C in
  the bass. ruff and mypy are clean.
- The web analysis still stops at notes and chords. Turning an analysis into a saved, visible
  tab is later work.

## Phase 5 audio analysis and note transcription (2026-12-25)

**Verified (actually run):**
- 151 unit tests pass, including chunk merge, repeated-pattern, and onset/pitch metric tests.
  18 integration tests pass against local postgres, redis, and minio.
- A signed-in user uploaded an 8.5s lesson wav. The worker extracted 16 kHz speech audio and
  22050 Hz analysis audio, transcribed speech, then ran Basic Pitch and librosa. The analysis
  stored 20 notes, 3 chord estimates, 33 onsets, and a tempo of about 86 bpm. Audio pipeline
  status was `succeeded`. The analysis page shows the detected notes and chords.
- Another user asking for `/analyses/{id}/audio` gets 404. ruff, mypy, web lint, typecheck, and
  `next build` are clean. Apply `0005_audio` after pulling this phase:
  `docker compose exec api uv run alembic upgrade head`.
- Known limits remain: Basic Pitch can hear speech as notes, chords are major/minor only, scores
  are uncalibrated, and source separation is not implemented. First metrics live in
  `backend/eval/note_metrics.py` and are not an accuracy claim.

## Phase 4 speech transcription and instruction extraction (2026-12-25)

**Verified (actually run):**
- 147 unit tests pass. Analysis integration tests pass against local postgres, redis, and minio.
- A signed-in user uploaded a short spoken lesson wav. The worker extracted 16 kHz audio,
  transcribed it with faster-whisper `base.en` (timestamps 0.0s–7.1s), and extracted grounded
  tuning, capo, and finger-placement instructions with Ollama `qwen2.5:7b-instruct`.
- The analysis page shows status, transcript timestamps, and extracted evidence. Logged-out
  requests get 401. YouTube URLs are rejected as analysis sources. OpenAI without a key raises
  a clear unavailable error and is never selected automatically.
- Search still returns live YouTube results. ruff, mypy, web lint, typecheck, and `next build`
  are clean.

**Note:** Docker workers reach host Ollama at `host.docker.internal:11434` and reuse the host
faster-whisper cache. Apply `0004_speech` after pulling this phase:
`docker compose exec api uv run alembic upgrade head`.

## Phase 3 search, playback, and uploads (2026-12-25)

**Verified (actually run):**
- 143 unit tests pass. Discovery integration tests pass against local postgres, redis, and minio.
- Live YouTube search with the configured key returned real tutorials. Results were stored and
  shown in the search UI, including next-page tokens.
- Tutorial pages play through the official YouTube embed. YouTube media is not downloaded.
- A signed-in user uploaded a wav with rights attestation. The file was stored and validated
  (`ready`, 1 second). Logged-out users are asked to log in. YouTube URLs are rejected as
  analysis sources.
- ruff, mypy, web lint, typecheck, and `next build` are clean.

**Note:** Docker Desktop was factory reset after a disk-full engine corruption. Compose is
running again with a fresh database. Apply migrations after a reset:
`docker compose exec api uv run alembic upgrade head`.

## Local AI pipeline prototype (2026-12-25)

**Verified (actually run):**
- 132 unit tests pass with all API keys removed and outbound network blocked (`uv run pytest`).
- 5 real local-model tests pass (`uv run pytest -m local_models`): faster-whisper `base.en`
  transcription with word timestamps, Basic Pitch detection of known pitches, and the full pipeline with
  and without Ollama. Those Ollama tests used `qwen2.5:3b-instruct`, which has since been removed
  from this machine (`ollama rm`). Re-run them with `NOFRET_TEST_OLLAMA_MODEL=qwen2.5:7b-instruct`,
  or pull the 3B model again.
- `nofret analyze` on a generated 12 s lesson video (macOS text-to-speech plus plucked tones) correctly
  resolved drop D and capo 2 and produced correct frets for the played notes. Vision was reported
  `unavailable` (no local weights).
- ruff and mypy (strict) are clean.

**Real tutorial run (22 min, 548 MB, user-supplied):** the first full `nofret analyze` used
`base.en` and `qwen2.5:3b-instruct` and completed with warnings in about 10 min, with a peak of
about 2.2 GB of memory. It detected open D tuning (explicit) and flagged a capo conflict: the
recording uses capo 1, but the lesson is taught without one. The earlier resolver picked 1 for the whole lesson, which was
wrong for the section taught without a capo. The timeline fix now follows each caught
statement. Most measures are flagged for review because of speech overlap. Fixes made from this
run: Ollama context/output limits, accurate timeout errors, per-chunk failure isolation,
local-first whisper loading (no Hugging Face request when cached), a whisper vocabulary prompt,
spelled-out tuning detection, and grounding checks for fret numbers, "Nth string from the
top", and section names.

**7B extraction on the saved transcript (2026-12-25):** keyword prefilter kept 202 of 310
segments. Compact per-type output with `qwen2.5:7b-instruct` finished in 11.4 minutes, kept 31
instructions, rejected 23, and truncated 0 chunks. The previous 7B filtered run took 15.2
minutes and lost 3 chunks to the output cap. Open D (`DADF#AD`) was kept. The model also kept
"you put a capo on the first fret" and did not extract "Without the capo". A full analyze
with 7B was not re-run after this change.

**Not verified:**
- End-to-end `nofret analyze` timing with `qwen2.5:7b-instruct` after the compact schema.
- The OpenAI providers are written but untested (no key, by design).
- Local ONNX guitar weights are still user-supplied and were not present for a local detector run.
- Peak memory of the 7B extraction run.

**Decisions:**
- Basic Pitch runs on its bundled ONNX model. TensorFlow and CoreML are excluded through uv overrides,
  because TensorFlow ≤ 2.15 has no Python 3.12 builds.
- faster-whisper receives pre-decoded 16 kHz audio, which avoids a PyAV API incompatibility
  (`metadata_errors`, av 19).
- `setuptools<81` is pinned because `resampy` (a Basic Pitch dependency) imports `pkg_resources`.
- The LLM is asked for a compact per-type object (only the keys that type uses). Validation
  still accepts omitted value fields, which default to none. List lengths and string lengths
  are bounded, and each chunk returns at most 12 items.
- LLM values outside an instruction's type are discarded (observed: a 3B model copied fret and
  finger values onto a capo instruction).
- Musically irrelevant transcript segments are skipped before the LLM (`LLM_PREFILTER`, default
  true). Evidence is still checked against the full transcript.

## Phase 0 audit findings

**Repository state.** One commit (`6decd2e Initial commit`) on `main`, tracking
`origin` = `github.com/lilys7/NOFRET`. The only file was `README.md` containing `# NOFRET`. There
is no existing code, dependencies, tests, CI, or infrastructure, so nothing needs preserving
and nothing conflicts with the target architecture.

**Local environment (verified 2026-12-24).**

| Capability | Result |
|---|---|
| Hardware | Apple M4, 24 GB RAM, no CUDA GPU |
| Node / pnpm | v24.11.0 / 10.28.2 |
| Python | 3.12.1 available (target); system default is 3.15.2 (too new for ML wheels) |
| uv | 0.13.7 |
| Docker / Compose | CLI 29.9.3 / v5.7.0 installed; **daemon not running** at audit time |
| ffmpeg | **missing** |
| psql / redis-server | missing (not needed locally; they run in compose) |
| gh CLI | 2.106.1 |
| API keys | none configured (OpenAI, YouTube, Roboflow) |

## Architecture decisions

1. Modular monolith (FastAPI) plus Celery workers split by queue (`default`, `cpu`, `gpu`). No
   Kubernetes or microservices.
2. Monorepo layout: `apps/web`, `packages/api-types`, `backend/`, `infra/`. pnpm workspaces and uv.
3. Python pinned to 3.12 for ML library compatibility.
4. Server-side revocable sessions (httpOnly cookie, hashed token) and Argon2id. No JWTs.
5. Same-origin `/api/*` proxy from Next.js to FastAPI to keep cookies first-party.
6. Analysis-level status plus per-pipeline status table, instead of putting parallel pipeline
   states in one column. **This is a proposed substitution from the spec and needs approval.**
7. YouTube is used for discovery and embed playback only. AI processing runs only on user-uploaded,
   rights-attested media.
8. LLMs extract statements only. Tablature comes from the deterministic music engine and reconciliation.
9. Every external provider sits behind a protocol with a labeled dev mock, and mocks are forbidden
   in production.
10. Vision code lives in `app/pipelines/vision/` and keeps the addendum's file names.

## Architectural risks

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | **Media rights vs. core product promise.** Users discover tutorials on YouTube, but NOFRET may not download or extract YouTube audio or video. The YouTube captions API only allows caption downloads by the video owner. | The search → select → analyze flow cannot analyze the YouTube video itself. Users must upload a recording they have rights to. This is the biggest product risk. | Make upload the analysis path. Link uploads to a YouTube tutorial for embedded playback and sync, with an explicit offset alignment step. Pursue creator partnerships for authorized sources later. |
| R2 | Vision model licensing. Version 3 lists YOLOv11 / YOLOv5 exports. Those weights are generally AGPL-3.0 or commercially licensed, and the CC BY 4.0 license covers the dataset, not the model or hosted inference. | Self-hosting weights in a closed-source service could breach AGPL. | Phase 7 verified availability and did not bundle weights. Default remains a user-supplied local ONNX file. Hosted Roboflow runs only when explicitly selected. A later detector can be trained with a more permissive license on the CC BY dataset. |
| R3 | Accuracy of guitar transcription. Basic Pitch is a general polyphonic model, so strummed chords, mixed instruments, and speech overlapping playing will degrade it. | Wrong notes lead to wrong tabs. | Separate guitar with Demucs when needed, run speech VAD to skip talking-only regions, mark low-confidence sections, and use the benchmark to quantify. Make no accuracy claims without measurements. |
| R4 | Vision generalization across camera angles, occlusion, and mirroring. The published mAP doesn't measure string/fret accuracy. | Fingering evidence may be unreliable. | Evaluate on a held-out labeled set first. Vision is optional evidence, so the pipeline degrades to speech+audio. |
| R5 | OpenAI model and timestamp support changes. Not all transcription models return segment timestamps. | Loss of the timestamp alignment that sync depends on. | Model configurable by env var. Phase 4 verifies timestamp support of the chosen model against a real sample. |
| R6 | Celery chord semantics. A raised exception in one parallel task blocks the reconcile callback. | One failed pipeline fails the whole analysis. | Pipeline tasks record failures and return normally. Reconcile decides on partial results. |
| R7 | Cost and abuse. Transcription plus LLM plus vision per upload is expensive. | Runaway spend. | Per-user quotas, duration limits, content-hash caching scoped per user, usage_records accounting, rate limits. |
| R8 | Cross-origin cookies between Vercel and AWS. | Auth breakage or CSRF exposure. | Same-origin proxy, SameSite=Lax, double-submit CSRF token. |
| R9 | No GPU locally (Apple M4) and Docker on ARM. | Some ML wheels (TensorFlow, MediaPipe) may lack linux/arm64 builds in containers. | Prefer ONNX/TFLite runtimes. Verify arm64 images in Phase 1/5, and fall back to `--platform linux/amd64` for affected workers. |
| R10 | Benchmark data rights. An annotated benchmark needs authorized recordings. | No measured accuracy, which means features can't be called production-ready. | The user supplies their own recordings or creator-licensed ones. Commit only annotations, not audio. |

## Implementation plan (per phase, condensed)

- **Phase 1:** scaffold `apps/web` (Next.js + Tailwind + shadcn + TanStack Query, palette tokens,
  landing page + nav), `backend/` (FastAPI app factory, settings via pydantic-settings, async
  SQLAlchemy, Alembic initial migration, Redis client, Celery app with a `ping` task),
  `/health/live` + `/health/ready`, Dockerfiles, `docker-compose.yml` (postgres, redis, minio,
  api, worker, web), a frontend page calling `/api/health/ready`, and GitHub Actions CI (lint, type,
  unit, build). Tests: health endpoints, DB/Redis connectivity, Celery ping round-trip.
- **Phase 2:** users, sessions, audit_logs, library_items models and migrations. Register, login,
  logout, and me endpoints. Argon2id, CSRF, rate limiting, ownership dependency, auth screens,
  account deletion. Tests: auth flows, cross-user access denial, migration up/down. Write `SECURITY.md` and `DATABASE.md`.
- **Phase 3:** YouTube Data API integration (search.list + videos.list for duration and
  embeddability), cached metadata, tutorials/songs/artists persistence, paginated search UI,
  embed player, presigned upload with rights attestation, and server-side media validation. Live test
  is gated on `YOUTUBE_API_KEY`.
- **Phase 4:** preprocessing (ffmpeg audio extraction), OpenAI transcription with timestamps,
  segmentation, strict extraction schema with evidence verification and retries, string/tuning
  normalizers, and persistence. Needs `OPENAI_API_KEY` and one real authorized sample.
- **Phase 5:** audio processor interface, librosa preprocessing, Basic Pitch notes, onsets,
  tempo, chord estimation, and pattern detection. Chunked processing for memory bounds. First benchmark metrics.
- **Phase 6:** music engine (tuning, capo, mapping, chords, fingering DP, notation, serialization)
  with extensive unit tests. *Could be done before Phase 4/5 since it has no external dependencies;
  recommended if API keys are delayed.*
- **Phase 7:** evaluate the Roboflow model (availability, license, per-class metrics, latency on
  held-out frames), then build the detector interface, geometry estimator, finger mapper, temporal
  tracking, and capo detector investigation.
- **Phase 8:** shared intermediate representation, provenance, conflict detection, candidate
  ranking, confidence aggregation, uncertainty handling, playability validation, and versioned
  output. Vision joins ranking only when a frame is marked suitable and has a string and fret.
- **Phase 9–14:** as specified, built on the IR and engine above.

## Incomplete tasks / next actions

- [ ] Review and approve the proposed substitutions (decisions 4, 5, 6) and the media-rights
      approach (R1).
- [x] Start Docker Desktop and install ffmpeg.
- [x] Free disk space, then `ollama pull qwen2.5:7b-instruct`.
- [x] Run `nofret analyze` on the user's authorized tutorial recording and review the result.
- [ ] Re-run full `nofret analyze` with 7B after the compact schema and review capo resolution.
- [ ] Provide API keys when ready: `OPENAI_API_KEY` (Phase 4). `YOUTUBE_API_KEY` is configured
      locally for Phase 3 search. `ROBOFLOW_API_KEY` was used for Phase 7 evaluation only.
- [ ] Identify at least one authorized guitar tutorial recording for end-to-end testing.
- [x] `DATABASE.md` and `SECURITY.md` for the Phase 2 account tables and auth controls.
- [ ] Later phases will create: `README.md` expansion, `AI_PIPELINE.md`, `DEPLOYMENT.md`, API docs.

## Known bugs

- Basic Pitch detects instructor speech as notes. Affected measures are flagged `needs_review` but not
  filtered (see AI_PIPELINE.md, section 7).
- Small local LLMs miss some stated instructions. On the 7B compact extraction, "Without the
  capo" was not extracted. The rule-based extractor still catches tuning and no-capo statements.

## Next recommended action

1. Review Phase 8 reconciliation, then commit when ready.
2. Keep vision out of fret choice until string numbers and absolute frets are reliable.
3. Render tabs in Phase 9 from the stored, validated arrangement.
