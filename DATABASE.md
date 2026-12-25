# NOFRET database

Phase 3 adds songs, tutorials, and upload records. Media files stay in object storage, never in
Postgres. YouTube audio and video are never downloaded.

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

## Migrations

```bash
cd backend
uv run alembic upgrade head
uv run alembic downgrade 0001_initial
```

`0001_initial` is the empty Phase 1 baseline. `0002_accounts` creates the account tables.
`0003_discovery` creates artists, songs, tutorials, and media_assets. Each revision can be
reversed with `downgrade`.

## Planned tables

analyses, pipeline_runs, analysis_jobs,
transcript_segments, musical_observations, audio_note_events, chord_events,
vision_observations, tuning_configurations, tab_arrangements, tab_sections, tab_measures,
user_corrections, processing_logs, usage_records.
