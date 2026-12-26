"""analysis source checks and status transitions."""

from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import HttpUrl

from app.ai.errors import ProviderUnavailableError
from app.ai.registry import get_transcriber
from app.models.analysis import Analysis
from app.schemas.analysis import AnalysisCreateRequest
from app.services.analyses import _reject_unsupported_source
from app.services.speech_job import InvalidTransitionError, transition
from tests.conftest import make_settings


def test_youtube_url_cannot_start_an_analysis() -> None:
    payload = AnalysisCreateRequest(
        media_asset_id=uuid4(),
        source_url=HttpUrl("https://www.youtube.com/watch?v=dQw4w9wgGcQ"),
    )
    with pytest.raises(HTTPException) as exc:
        _reject_unsupported_source(payload)
    assert exc.value.status_code == 400
    assert "youtube" in str(exc.value.detail)


def test_analysis_status_transitions() -> None:
    analysis = Analysis(status="queued")
    transition(analysis, "preprocessing")
    transition(analysis, "analyzing")
    transition(analysis, "completed")
    assert analysis.status == "completed"


def test_completed_analysis_cannot_move_backwards() -> None:
    analysis = Analysis(status="completed")
    with pytest.raises(InvalidTransitionError):
        transition(analysis, "analyzing")


def test_openai_without_key_is_unavailable() -> None:
    settings = make_settings(speech_provider="openai", openai_api_key=None)
    with pytest.raises(ProviderUnavailableError):
        get_transcriber(settings)
