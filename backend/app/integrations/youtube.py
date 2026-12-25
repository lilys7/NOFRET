"""youtube data api client. discovery and metadata only; never downloads media."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import httpx

from app.core.config import Settings, get_settings


class YoutubeError(Exception):
    pass


class YoutubeNotConfigured(YoutubeError):
    pass


@dataclass(frozen=True)
class YoutubeVideo:
    video_id: str
    title: str
    channel_id: str
    channel_title: str
    description: str
    thumbnail_url: str | None
    duration_seconds: int | None
    embeddable: bool
    published_at: datetime | None


@dataclass(frozen=True)
class YoutubeSearchPage:
    videos: list[YoutubeVideo]
    next_page_token: str | None
    prev_page_token: str | None


class YoutubeClient(Protocol):
    async def search(
        self, query: str, *, page_token: str | None = None, max_results: int = 10
    ) -> YoutubeSearchPage: ...


def parse_iso8601_duration(value: str) -> int | None:
    if not value.startswith("PT"):
        return None
    hours = minutes = seconds = 0
    number = ""
    for char in value[2:]:
        if char.isdigit():
            number += char
            continue
        if not number:
            return None
        amount = int(number)
        number = ""
        if char == "H":
            hours = amount
        elif char == "M":
            minutes = amount
        elif char == "S":
            seconds = amount
        else:
            return None
    return hours * 3600 + minutes * 60 + seconds


def discovery_query(query: str, kind: str) -> str:
    cleaned = " ".join(query.split())
    lowered = cleaned.lower()
    if kind == "creator":
        suffix = "guitar lesson"
    elif kind == "artist":
        suffix = "guitar tutorial"
    else:
        suffix = "guitar lesson"
    if "guitar" in lowered:
        return cleaned
    return f"{cleaned} {suffix}"


class HttpYoutubeClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _key(self) -> str:
        if self.settings.youtube_api_key is None:
            raise YoutubeNotConfigured("youtube api key is not configured")
        return self.settings.youtube_api_key.get_secret_value()

    async def search(
        self, query: str, *, page_token: str | None = None, max_results: int = 10
    ) -> YoutubeSearchPage:
        key = self._key()
        params: dict[str, str | int] = {
            "part": "snippet",
            "type": "video",
            "maxResults": max_results,
            "q": query,
            "key": key,
            "safeSearch": "none",
        }
        if page_token:
            params["pageToken"] = page_token
        async with httpx.AsyncClient(timeout=15.0) as client:
            search_response = await client.get(
                f"{self.settings.youtube_api_base_url}/search", params=params
            )
            if search_response.status_code >= 400:
                raise YoutubeError("youtube search failed")
            payload = search_response.json()
            ids = [
                item.get("id", {}).get("videoId")
                for item in payload.get("items", [])
                if item.get("id", {}).get("videoId")
            ]
            videos = await self._videos(client, key, ids)
        return YoutubeSearchPage(
            videos=videos,
            next_page_token=payload.get("nextPageToken"),
            prev_page_token=payload.get("prevPageToken"),
        )

    async def _videos(
        self, client: httpx.AsyncClient, key: str, ids: list[str]
    ) -> list[YoutubeVideo]:
        if not ids:
            return []
        response = await client.get(
            f"{self.settings.youtube_api_base_url}/videos",
            params={
                "part": "snippet,contentDetails,status",
                "id": ",".join(ids),
                "key": key,
            },
        )
        if response.status_code >= 400:
            raise YoutubeError("youtube video lookup failed")
        by_id = {item["id"]: item for item in response.json().get("items", [])}
        videos: list[YoutubeVideo] = []
        for video_id in ids:
            item = by_id.get(video_id)
            if item is None:
                continue
            snippet = item.get("snippet", {})
            thumbs = snippet.get("thumbnails", {})
            thumb = (thumbs.get("medium") or thumbs.get("high") or thumbs.get("default") or {}).get(
                "url"
            )
            published = snippet.get("publishedAt")
            published_at = None
            if published:
                published_at = datetime.fromisoformat(published.replace("Z", "+00:00"))
            videos.append(
                YoutubeVideo(
                    video_id=video_id,
                    title=snippet.get("title") or "untitled",
                    channel_id=snippet.get("channelId") or "",
                    channel_title=snippet.get("channelTitle") or "unknown creator",
                    description=snippet.get("description") or "",
                    thumbnail_url=thumb,
                    duration_seconds=parse_iso8601_duration(
                        item.get("contentDetails", {}).get("duration") or ""
                    ),
                    embeddable=bool(item.get("status", {}).get("embeddable", False)),
                    published_at=published_at,
                )
            )
        return videos


def get_youtube_client() -> HttpYoutubeClient:
    return HttpYoutubeClient()
