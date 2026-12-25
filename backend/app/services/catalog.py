"""persist youtube metadata and serve search results."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.base import utcnow
from app.integrations.youtube import (
    YoutubeClient,
    YoutubeError,
    YoutubeNotConfigured,
    YoutubeVideo,
    discovery_query,
)
from app.models import Artist, Song, Tutorial
from app.schemas.catalog import SearchResponse, SongResponse, SongSearchResponse, TutorialResponse


def tutorial_response(tutorial: Tutorial) -> TutorialResponse:
    embed_url = None
    if tutorial.embeddable:
        embed_url = f"https://www.youtube.com/embed/{tutorial.youtube_video_id}"
    return TutorialResponse(
        id=tutorial.id,
        youtube_video_id=tutorial.youtube_video_id,
        song_id=tutorial.song_id,
        title=tutorial.title,
        channel_id=tutorial.channel_id,
        channel_title=tutorial.channel_title,
        description=tutorial.description,
        thumbnail_url=tutorial.thumbnail_url,
        duration_seconds=tutorial.duration_seconds,
        embeddable=tutorial.embeddable,
        published_at=tutorial.published_at,
        embed_url=embed_url,
    )


async def _get_or_create_artist(db: AsyncSession, name: str) -> Artist:
    result = await db.execute(select(Artist).where(Artist.name == name))
    artist = result.scalar_one_or_none()
    if artist is not None:
        return artist
    artist = Artist(name=name)
    db.add(artist)
    await db.flush()
    return artist


async def _get_or_create_song(db: AsyncSession, title: str, artist: Artist | None) -> Song:
    stmt = select(Song).where(Song.title == title)
    if artist is None:
        stmt = stmt.where(Song.artist_id.is_(None))
    else:
        stmt = stmt.where(Song.artist_id == artist.id)
    result = await db.execute(stmt)
    song = result.scalar_one_or_none()
    if song is not None:
        return song
    song = Song(title=title, artist_id=artist.id if artist else None)
    db.add(song)
    await db.flush()
    return song


async def upsert_tutorial(db: AsyncSession, video: YoutubeVideo, *, song: Song | None) -> Tutorial:
    result = await db.execute(select(Tutorial).where(Tutorial.youtube_video_id == video.video_id))
    tutorial = result.scalar_one_or_none()
    if tutorial is None:
        tutorial = Tutorial(youtube_video_id=video.video_id)
        db.add(tutorial)
    tutorial.song_id = song.id if song else tutorial.song_id
    tutorial.title = video.title
    tutorial.channel_id = video.channel_id
    tutorial.channel_title = video.channel_title
    tutorial.description = video.description
    tutorial.thumbnail_url = video.thumbnail_url
    tutorial.duration_seconds = video.duration_seconds
    tutorial.embeddable = video.embeddable
    tutorial.published_at = video.published_at
    tutorial.fetched_at = utcnow()
    await db.flush()
    return tutorial


async def search_tutorials(
    db: AsyncSession,
    client: YoutubeClient,
    *,
    query: str,
    kind: str,
    page_token: str | None,
) -> SearchResponse:
    cleaned = query.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="search query is required"
        )
    try:
        page = await client.search(discovery_query(cleaned, kind), page_token=page_token)
    except YoutubeNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except YoutubeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    artist = await _get_or_create_artist(db, cleaned) if kind == "artist" else None
    song = await _get_or_create_song(db, cleaned, artist) if kind in {"song", "artist"} else None
    items: list[TutorialResponse] = []
    for video in page.videos:
        tutorial = await upsert_tutorial(db, video, song=song)
        items.append(tutorial_response(tutorial))
    await db.commit()
    return SearchResponse(
        query=cleaned,
        kind=kind,
        items=items,
        next_page_token=page.next_page_token,
        prev_page_token=page.prev_page_token,
    )


async def search_songs(
    db: AsyncSession,
    client: YoutubeClient,
    *,
    query: str,
    page_token: str | None,
) -> SongSearchResponse:
    tutorials = await search_tutorials(db, client, query=query, kind="song", page_token=page_token)
    result = await db.execute(
        select(Song)
        .options(selectinload(Song.artist), selectinload(Song.tutorials))
        .where(Song.title == query.strip())
    )
    songs = list(result.scalars().unique())
    if not songs and tutorials.items:
        song_ids = {item.song_id for item in tutorials.items if item.song_id}
        if song_ids:
            loaded = await db.execute(
                select(Song)
                .options(selectinload(Song.artist), selectinload(Song.tutorials))
                .where(Song.id.in_(song_ids))
            )
            songs = list(loaded.scalars().unique())
    return SongSearchResponse(
        query=query.strip(),
        items=[
            SongResponse(
                id=song.id,
                title=song.title,
                artist_name=song.artist.name if song.artist else None,
                tutorials=[tutorial_response(item) for item in song.tutorials],
            )
            for song in songs
        ],
        next_page_token=tutorials.next_page_token,
    )


async def get_tutorial(db: AsyncSession, tutorial_id: UUID) -> TutorialResponse:
    tutorial = await db.get(Tutorial, tutorial_id)
    if tutorial is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="tutorial not found")
    return tutorial_response(tutorial)


async def get_song(db: AsyncSession, song_id: UUID) -> SongResponse:
    result = await db.execute(
        select(Song)
        .options(selectinload(Song.artist), selectinload(Song.tutorials))
        .where(Song.id == song_id)
    )
    song = result.scalar_one_or_none()
    if song is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="song not found")
    return SongResponse(
        id=song.id,
        title=song.title,
        artist_name=song.artist.name if song.artist else None,
        tutorials=[tutorial_response(item) for item in song.tutorials],
    )
