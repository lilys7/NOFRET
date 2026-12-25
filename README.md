# NOFRET

AI-assisted guitar tutorial transcription: turn an instructor's actual arrangement into
structured, editable tablature.

Status: Phase 3 search, tutorial playback, and authorized uploads, on top of accounts and the
Phase 1 foundation. The local AI pipeline still runs from the command line. See
[PROJECT_STATUS.md](PROJECT_STATUS.md).

```bash
cp .env.example .env
docker compose up -d postgres redis minio
cd backend && uv sync && uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
# another terminal
pnpm install && pnpm --filter web dev
```

- Web: http://localhost:3000
- API docs: http://localhost:8000/docs
- Local analysis: `cd backend && uv run nofret analyze /path/to/recording.mp4`

- [ARCHITECTURE.md](ARCHITECTURE.md): system design and decisions
- [DEVELOPMENT.md](DEVELOPMENT.md): local setup and workflow
- [DATABASE.md](DATABASE.md): current tables and migrations
- [SECURITY.md](SECURITY.md): sessions, CSRF, and access control
- [AI_PIPELINE.md](AI_PIPELINE.md): local models, hardware, configuration
- [.env.example](.env.example): configuration reference (placeholders only)
