from __future__ import annotations

import asyncio
import random
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
import httpx

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36"
)


@dataclass
class PagePart:
    page: int
    cid: str
    title: str
    duration_sec: int = 0


@dataclass
class ProbeResult:
    platform: str
    video_uid: str
    source_url: str
    title: str
    author: str = ""
    cover_url: str = ""
    duration_sec: int = 0
    supports_danmaku: bool = False
    estimated_danmaku_count: int | None = None
    available_qualities: list[str] = field(default_factory=lambda: ["1080p", "720p", "480p"])
    available_subtitles: list[str] = field(default_factory=list)
    parts: list[PagePart] = field(default_factory=list)
    extra: dict = field(default_factory=dict)


@dataclass
class MediaDownloadOutput:
    video_path: Path | None = None
    audio_path: Path | None = None
    subtitle_path: Path | None = None
    resolution: str = ""
    file_size_bytes: int = 0


ProgressCallback = Callable[[int, str], Awaitable[None]]


async def polite_get(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    max_retries: int = 3,
    base_delay: float = 0.6,
) -> httpx.Response:
    """Polite HTTP GET with randomized jitter and exponential backoff."""
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        if attempt > 0:
            delay = base_delay * (2 ** (attempt - 1)) + random.uniform(0.15, 0.55)
            await asyncio.sleep(delay)
        else:
            await asyncio.sleep(random.uniform(0.08, 0.28))

        try:
            resp = await client.get(url, params=params, headers=headers)
            if resp.status_code in (429, 502, 503, 504):
                last_exc = httpx.HTTPStatusError(
                    f"HTTP {resp.status_code}", request=resp.request, response=resp
                )
                continue
            return resp
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            continue

    if last_exc:
        raise last_exc
    raise RuntimeError(f"Request failed after {max_retries} attempts: {url}")


class BasePlatformAdapter(ABC):
    platform_name: str = "generic"
    supports_danmaku: bool = False

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        """Return True if this adapter matches the input URL."""

    @abstractmethod
    async def probe(self, url: str, *, cookie: str = "") -> ProbeResult:
        """Fetch lightweight video metadata without downloading heavy media."""

    async def fetch_danmaku(
        self,
        probe_result: ProbeResult,
        *,
        cookie: str = "",
        part_index: int = 1,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """Fetch raw danmaku list normalized to standard dict items."""
        return []

    @abstractmethod
    async def download_media(
        self,
        probe_result: ProbeResult,
        output_dir: Path,
        *,
        quality: str = "720p",
        audio_only: bool = False,
        download_subtitles: bool = True,
        cookie: str = "",
        progress_cb: ProgressCallback | None = None,
    ) -> MediaDownloadOutput:
        """Download video/audio/subtitles to output_dir."""
