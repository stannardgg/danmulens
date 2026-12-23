from __future__ import annotations

from pathlib import Path

from app.services.crawlers.base import (
    BasePlatformAdapter,
    MediaDownloadOutput,
    ProbeResult,
    ProgressCallback,
)
from app.services.crawlers.ytdlp_wrapper import ytdlp_download_media, ytdlp_extract_info


class NiconicoAdapter(BasePlatformAdapter):
    platform_name = "niconico"
    supports_danmaku = False  # Video + subtitles supported via yt-dlp; nvcomment optional

    def can_handle(self, url: str) -> bool:
        low = (url or "").lower()
        return "nicovideo.jp" in low or "nico.ms" in low

    async def probe(self, url: str, *, cookie: str = "") -> ProbeResult:
        info = await ytdlp_extract_info(url, cookie=cookie, referer="https://www.nicovideo.jp/")
        return ProbeResult(
            platform="niconico",
            video_uid=str(info.get("id") or "nico"),
            source_url=str(info.get("webpage_url") or url),
            title=str(info.get("title") or "Niconico Video"),
            author=str(info.get("uploader") or ""),
            cover_url=str(info.get("thumbnail") or ""),
            duration_sec=int(info.get("duration") or 0),
            supports_danmaku=False,
            available_qualities=["1080p", "720p", "480p"],
            available_subtitles=list((info.get("subtitles") or {}).keys())[:6],
        )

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
        return await ytdlp_download_media(
            probe_result.source_url,
            output_dir,
            quality=quality,
            audio_only=audio_only,
            download_subtitles=download_subtitles,
            cookie=cookie,
            referer="https://www.nicovideo.jp/",
            progress_cb=progress_cb,
        )


class GenericYtdlpAdapter(BasePlatformAdapter):
    """Fallback adapter covering 1,000+ yt-dlp supported websites for video + subtitle capture."""

    platform_name = "generic"
    supports_danmaku = False

    def can_handle(self, url: str) -> bool:
        return bool(url)

    async def probe(self, url: str, *, cookie: str = "") -> ProbeResult:
        info = await ytdlp_extract_info(url, cookie=cookie)
        extractor = str(info.get("extractor_key") or info.get("extractor") or "generic").lower()
        return ProbeResult(
            platform=extractor[:32],
            video_uid=str(info.get("id") or "video"),
            source_url=str(info.get("webpage_url") or url),
            title=str(info.get("title") or "视频内容"),
            author=str(info.get("uploader") or info.get("channel") or ""),
            cover_url=str(info.get("thumbnail") or ""),
            duration_sec=int(info.get("duration") or 0),
            supports_danmaku=False,
            available_qualities=["1080p", "720p", "480p"],
            available_subtitles=list((info.get("subtitles") or {}).keys())[:8],
        )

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
        return await ytdlp_download_media(
            probe_result.source_url,
            output_dir,
            quality=quality,
            audio_only=audio_only,
            download_subtitles=download_subtitles,
            cookie=cookie,
            progress_cb=progress_cb,
        )
