# NOFRET database

Phase 8 adds reconciliation results and user corrections. Phase 7 adds vision observations for sampled frames. Phase 5 adds audio note events, chord estimates, tempo, onsets, and repeated patterns.
Media files stay in object storage, never in Postgres. YouTube audio and video are never downloaded.

## Conventions

- UUID primary keys
- foreign keys with explicit `ON DELETE` behavior
- indexes on lookup and ownership columns
- timestamps stored with time zone
- every private query is scoped by the owning user

## Current tables

### `users`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| email | varchar(320) | unique, stored lowercase |
| password_hash | varchar(255) | Argon2id hash, never the raw password |
| display_name | varchar(80) | profile name shown in the UI |
| created_at | timestamptz | |
| updated_at | timestamptz | |

### `sessions`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| user_id | uuid | references `users.id`, cascade delete |
| token_hash | varchar(64) | SHA-256 of the cookie token, unique |
| expires_at | timestamptz | indexed |
| created_at | timestamptz | |
| revoked_at | timestamptz | set on logout |
| user_agent | varchar(300) | optional |
| ip_address | varchar(64) | optional |

The raw session token lives only in an httpOnly cookie. Logout and account deletion make the
stored row unusable.

### `audit_logs`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| user_id | uuid | references `users.id`, set null on delete |
| action | varchar(64) | for example `auth.login` or `auth.account_deleted` |
| ip_address | varchar(64) | |
| user_agent | varchar(300) | |
| details | jsonb | small event metadata, never passwords or tokens |
| created_at | timestamptz | |

### `library_items`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| owner_id | uuid | references `users.id`, cascade delete |
| title | varchar(200) | |
| notes | text | optional |
| created_at | timestamptz | |
| updated_at | timestamptz | |

Phase 2 library items are private notes owned by one user. Song and arrangement links arrive
when those tables exist.

### `artists`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| name | varchar(200) | unique |

### `songs`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| title | varchar(300) | indexed |
| artist_id | uuid | optional reference to `artists.id` |

### `tutorials`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| youtube_video_id | varchar(16) | unique |
| song_id | uuid | optional |
| title | varchar(300) | |
| channel_id | varchar(64) | |
| channel_title | varchar(200) | |
| thumbnail_url | varchar(500) | |
| duration_seconds | integer | |
| embeddable | boolean | |
| fetched_at | timestamptz | metadata cache time |

Only YouTube metadata is stored. Playback uses the official embed URL.

### `media_assets`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| owner_id | uuid | references `users.id`, cascade delete |
| tutorial_id | uuid | optional linked tutorial |
| storage_key | varchar(500) | object key in S3/MinIO |
| original_filename | varchar(255) | |
| status | varchar(32) | `pending`, `ready`, or `rejected` |
| rights_attested | boolean | must be true before upload |
| rejection_reason | text | set when validation fails |
| retention_expires_at | timestamptz | |

### `analyses`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| owner_id | uuid | references `users.id`, cascade delete |
| media_asset_id | uuid | references `media_assets.id`, cascade delete |
| tutorial_id | uuid | optional linked tutorial |
| status | varchar(32) | queued, preprocessing, analyzing, completed, completed_with_warnings, failed |
| error | text | set when analysis fails |
| speech_provider / speech_model | varchar | transcription provider actually used |
| llm_provider / llm_model | varchar | extraction provider actually used |
| audio_provider / audio_model | varchar | note transcription provider actually used |
| tempo_bpm | float | estimated tempo, or null |
| beat_times | jsonb | beat timestamps in seconds |
| onset_times | jsonb | onset timestamps in seconds |
| repeated_patterns | jsonb | repeated pitch figures and their start times |
| derived_audio_key | varchar(500) | extracted wav in object storage |
| warnings | jsonb | non-fatal issues, such as llm unavailable |
| rejected_extractions | jsonb | llm items whose quotes were not in the transcript |

### `pipeline_runs`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | references `analyses.id`, cascade delete |
| name | varchar(32) | `preprocess`, `speech`, `audio`, or `vision` |
| status | varchar(32) | pending, running, succeeded, failed, skipped, unavailable |
| provider / model | varchar | |
| error | text | |
| notes | jsonb | |

Phase 8 runs preprocess, speech, audio, vision, and reconcile. Audio-only uploads skip vision. A missing detector marks vision `unavailable` and does not fail the analysis.

### `analysis_jobs`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | references `analyses.id`, cascade delete |
| celery_task_id | varchar(64) | |
| idempotency_key | varchar(200) | unique |
| status | varchar(32) | |
| expires_at | timestamptz | |

### `transcript_segments`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | references `analyses.id`, cascade delete |
| segment_index | integer | whisper segment id |
| start_seconds / end_seconds | float | timestamps from the transcriber |
| text | text | verbatim transcript text |
| words | jsonb | optional word timestamps |

### `musical_observations`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | references `analyses.id`, cascade delete |
| observation_key | varchar(64) | stable id within the analysis |
| type | varchar(32) | tuning, capo, chord, and other instruction types |
| source | varchar(32) | transcript_explicit or transcript_inferred |
| evidence | text | quote that must appear in the transcript |
| payload | jsonb | remaining instruction fields |

### `audio_note_events`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | references `analyses.id`, cascade delete |
| start_seconds / end_seconds | float | note timing |
| pitch_midi | integer | midi note number |
| amplitude | float | uncalibrated model score |

### `chord_events`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | references `analyses.id`, cascade delete |
| start_seconds / end_seconds | float | estimate window |
| label | varchar(16) | major or minor label |
| score | float | template similarity, uncalibrated |

### `vision_observations`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | references `analyses.id`, cascade delete |
| frame_index / frame_time | integer / float | sampled frame order and timestamp |
| payload | jsonb | raw detections plus geometry, finger maps, capo investigation, tracks |
| suitable_for_tab | boolean | always false in phase 7 |

### `user_corrections`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | references `analyses.id`, cascade delete |
| owner_id | uuid | references `users.id`, cascade delete |
| kind | varchar(32) | `tuning`, `capo`, or `note_position` |
| t_start / t_end | float | time range the correction applies to |
| payload | jsonb | correction values; original model rows stay unchanged |

The Phase 10 editor will write these rows. Phase 8 reads them if present.

### `reconciliation_results`

| column | type | notes |
|---|---|---|
| id | uuid | primary key |
| analysis_id | uuid | unique, references `analyses.id`, cascade delete |
| schema_version | varchar(32) | reconciliation schema, currently `0.1.0` |
| ir_schema_version | varchar(32) | shared ir schema, currently `0.4.0` |
| confidence | float | uncalibrated aggregate |
| needs_review | boolean | |
| validation_ok | boolean | playability check result |
| payload | jsonb | versioned reconciliation record, including the stored arrangement |

## Migrations

```bash
cd backend
uv run alembic upgrade head
uv run alembic downgrade 0001_initial
```

`0001_initial` is the empty Phase 1 baseline. `0002_accounts` creates the account tables.
`0003_discovery` creates artists, songs, tutorials, and media_assets. `0004_speech` creates
analyses, pipeline_runs, analysis_jobs, transcript_segments, and musical_observations.
`0005_audio` adds audio summary fields on analyses plus `audio_note_events` and `chord_events`.
`0006_vision` creates `vision_observations`. `0007_reconciliation` creates
`user_corrections` and `reconciliation_results`.
Each revision can be reversed with `downgrade`.

## Planned tables

tuning_configurations, tab_arrangements,
tab_sections, tab_measures, processing_logs, usage_records.
