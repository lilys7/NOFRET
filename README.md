# NOFRET

AI-assisted guitar tutorial transcription: turn an instructor's actual arrangement into
structured, editable tablature.

Status: local AI pipeline prototype (command line). See [PROJECT_STATUS.md](PROJECT_STATUS.md).

```bash
cd backend && uv sync && uv run nofret doctor
uv run nofret analyze /path/to/recording.mp4
```

- [ARCHITECTURE.md](ARCHITECTURE.md): system design and decisions
- [DEVELOPMENT.md](DEVELOPMENT.md): local setup and workflow
- [AI_PIPELINE.md](AI_PIPELINE.md): local models, hardware, configuration
- [.env.example](.env.example): configuration reference (placeholders only)
