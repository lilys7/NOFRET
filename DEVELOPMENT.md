# NOFRET Development Guide

Status: the local AI pipeline, Phase 1 stack, Phase 2 accounts/library, Phase 3 search and
uploads, Phase 4 speech analysis, Phase 5 audio analysis, Phase 6 music engine, Phase 7
vision observations, and Phase 8 reconciliation are in this repo. Copy `.env.example` to `.env` before starting services. If host port 5432 is taken, set
`POSTGRES_PORT=5433` and point `DATABASE_URL` at that port. Search needs `YOUTUBE_API_KEY`.
Browser uploads need `S3_PUBLIC_ENDPOINT_URL=http://localhost:9000`. Speech analysis uses local
faster-whisper and Ollama by default. Audio analysis uses local Basic Pitch and librosa. The
music engine maps those notes to frets using the tuning and capo in effect at each timestamp.
Vision samples video frames and stores uncertain geometry. Reconciliation merges the pipeline
outputs, keeps conflicts, and stores a versioned arrangement. Tabs are not rendered yet.
Docker workers reach Ollama at
`host.docker.internal:11434`. Apply `0007_reconciliation` after pulling this phase.

## 1. Prerequisites

| Tool | Required version | Notes |
|---|---|---|
| Node.js | 22 LTS or 24 | verified locally: v24.11.0 |
| pnpm | 10.x | verified locally: 10.28.2 |
| Python | **3.12** | verified locally: 3.12.1. Do not use the system 3.15; ML wheels lag new CPython releases |
| uv | ≥ 0.5 | verified locally: 0.13.7 |
| Docker Desktop | with Compose v2 | installed (29.9.3, Compose 5.7.0); **daemon must be running** |
| ffmpeg | 6+ | verified locally: 9.1; required by the AI pipeline |
| Ollama | recent | local LLM server for instruction extraction (`brew install ollama`) |

macOS install of missing tools:

```bash
brew install ffmpeg ollama
open -a Docker   # start the docker daemon
```

PostgreSQL and Redis do not need local installs. They run in Docker Compose.

## 2. First-time setup (works now)

```bash
git clone https://github.com/lilys7/NOFRET.git
cd NOFRET
cp .env.example .env          # then fill in real values locally; never commit .env
```

## 2a. Local AI pipeline (works now, no api keys)

```bash
cd backend
uv sync
uv run nofret models pull                 # faster-whisper model
ollama serve & ollama pull qwen2.5:7b-instruct
uv run nofret doctor
uv run nofret analyze /path/to/your/recording.mp4 --out ../tmp/analysis.json
uv run pytest                              # unit tests
uv run pytest -m local_models              # real local models
```

## 3. Running the stack with Docker

```bash
docker compose up -d postgres redis minio        # infrastructure only
docker compose exec api uv run alembic upgrade head # apply migrations
docker compose up api worker web                 # app services
```

- Web: http://localhost:3000
- API: http://localhost:8000 (OpenAPI docs at `/docs`)
- Health: `GET /health/live`, `GET /health/ready` (checks postgres, redis, storage)
- MinIO console: http://localhost:9001

## 4. Running services natively

```bash
# backend
cd backend
uv python install 3.12
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

# worker (separate terminal)
cd backend
uv run celery -A app.workers.celery_app worker -Q default,cpu --loglevel=info

# frontend (separate terminal)
pnpm install
pnpm --filter web dev
```

## 5. Quality checks

```bash
# backend
cd backend
uv run ruff format --check . && uv run ruff check .
uv run mypy app
uv run pytest tests/unit
uv run alembic upgrade head
uv run pytest -m integration             # requires postgres, redis, and minio
uv run pytest -m live                    # real youtube search; skipped without YOUTUBE_API_KEY
# integration tests cover speech and audio analysis with fake models; real local models stay on
# `uv run pytest -m local_models`

# frontend
pnpm --filter web lint
pnpm --filter web typecheck
pnpm --filter web test
pnpm --filter web build
pnpm --filter web exec playwright test   # e2e, requires full stack
```

Test markers:
- `unit`: pure logic, no I/O.
- `integration`: real Postgres, Redis, and MinIO from compose. External AI providers are replaced
  by recorded fixtures.
- `local_models`: runs the real local models (faster-whisper, Basic Pitch, and Ollama with the extra
  `ollama` marker). No keys are needed, and network is still blocked except localhost.
- `live`: hits real cloud services (YouTube, optional OpenAI). Auto-skipped when the matching key is
  absent, and never run on untrusted CI branches.

## 6. Development mocks

External providers have dev mocks (`Dev*Mock`) selectable via `*_PROVIDER=mock` env vars. They
are only allowed when `APP_ENV` is `development` or `test`, and startup fails if a mock is configured
in `production`. Mock results carry `source="dev_mock"`, and the UI labels them as mock data. A
phase is never marked complete based on mocked results alone.

## 7. Git workflow

- `main` is always releasable and protected. Changes land via pull requests with green CI.
- Branch naming: `phase-<n>/<short-topic>` (for example `phase-1/foundation`) or `fix/<topic>`.
- Small, focused commits. Squash-merge PRs.
- Database changes always ship with an Alembic migration that has a working `downgrade`.
- Never commit `.env`, media files, model weights, or benchmark audio. Only annotations and
  small, licensed fixtures go in the repo.

## 8. Code conventions

- Python: ruff (format + lint), mypy strict on `app/`, type hints everywhere, thin routes,
  logic in services, and providers behind protocols.
- TypeScript: strict mode, ESLint + Prettier, server state via TanStack Query, forms via React
  Hook Form + Zod, and API types imported from `packages/api-types`.
- Comments: short and lowercase. No decorative divider lines.
