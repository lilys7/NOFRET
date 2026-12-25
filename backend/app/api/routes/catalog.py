"""song and tutorial discovery endpoints."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.api.deps import DbSession
from app.core.rate_limit import enforce_search_rate_limit
from app.integrations.youtube import get_youtube_client
from app.schemas.catalog import SearchResponse, SongResponse, SongSearchResponse, TutorialResponse
from app.services import catalog as catalog_service

router = APIRouter(tags=["catalog"])


@router.get("/tutorials/search", response_model=SearchResponse)
async def search_tutorials(
    request: Request,
    db: DbSession,
    q: str = Query(min_length=1, max_length=200),
    kind: Literal["song", "artist", "creator"] = "song",
    page_token: str | None = None,
) -> SearchResponse:
    await enforce_search_rate_limit(request)
    return await catalog_service.search_tutorials(
        db, get_youtube_client(), query=q, kind=kind, page_token=page_token
    )


@router.get("/tutorials/{tutorial_id}", response_model=TutorialResponse)
async def get_tutorial(tutorial_id: UUID, db: DbSession) -> TutorialResponse:
    return await catalog_service.get_tutorial(db, tutorial_id)


@router.get("/songs/search", response_model=SongSearchResponse)
async def search_songs(
    request: Request,
    db: DbSession,
    q: str = Query(min_length=1, max_length=200),
    page_token: str | None = None,
) -> SongSearchResponse:
    await enforce_search_rate_limit(request)
    return await catalog_service.search_songs(
        db, get_youtube_client(), query=q, page_token=page_token
    )


@router.get("/songs/{song_id}", response_model=SongResponse)
async def get_song(song_id: UUID, db: DbSession) -> SongResponse:
    return await catalog_service.get_song(db, song_id)
