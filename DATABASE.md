# NOFRET database

Phase 2 adds accounts and the private library. Later phases add songs, tutorials, uploads,
analyses, and tablature. Media files stay in object storage, never in Postgres.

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

## Migrations

```bash
cd backend
uv run alembic upgrade head
uv run alembic downgrade 0001_initial
```

`0001_initial` is the empty Phase 1 baseline. `0002_accounts` creates the four tables above
and can be reversed with `downgrade`.

## Planned tables

artists, songs, tutorials, media_assets, analyses, pipeline_runs, analysis_jobs,
transcript_segments, musical_observations, audio_note_events, chord_events,
vision_observations, tuning_configurations, tab_arrangements, tab_sections, tab_measures,
user_corrections, processing_logs, usage_records.
