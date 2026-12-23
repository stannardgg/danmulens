from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path
from typing import Any
import yt_dlp

from app.services.crawlers.base import MediaDownloadOutput, ProgressCallback


def _quality_to_format_selector(quality: str, audio_only: bool) -> str:
    if audio_only:
        return "bestaudio[ext=m4a]/bestaudio/best"
    q = (quality or "720p").lower().strip()
    height_map = {
        "4k": 2160,
        "2160p": 2160,
        "1080p": 1080,
        "720p": 720,
        "480p": 480,
        "360p": 360,
    }
    if q in height_map:
        h = height_map[q]
        return f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
    return "bestvideo+bestaudio/best"


def _write_netscape_cookie_header_headers(cookie: str, referer: str | None = None) -> dict[str, str]:
    headers: dict[str, str] = {}
    if cookie:
        headers["Cookie"] = cookie.strip()
    if referer:
        headers["Referer"] = referer
    return headers


async def ytdlp_extract_info(
    url: str,
    *,
    cookie: str = "",
    referer: str | None = None,
    extra_opts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run yt-dlp metadata extraction off the event loop with zero shell execution."""
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
        "http_headers": _write_netscape_cookie_header_headers(cookie, referer),
    }
    if extra_opts:
        opts.update(extra_opts)

    def _run() -> dict[str, Any]:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return info or {}

    return await asyncio.to_thread(_run)


async def ytdlp_download_media(
    url: str,
    output_dir: Path,
    *,
    quality: str = "720p",
    audio_only: bool = False,
    download_subtitles: bool = True,
    cookie: str = "",
    referer: str | None = None,
    progress_cb: ProgressCallback | None = None,
) -> MediaDownloadOutput:
    """
    Download video/audio/subtitles via yt-dlp Python API (never invoking a shell).
    Maps progress hooks safely back onto the asyncio loop.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    loop = asyncio.get_running_loop()
    last_reported = [-1]

    def _hook(d: dict[str, Any]) -> None:
        if progress_cb is None:
            return
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            if total > 0:
                pct = min(95, int((downloaded / total) * 100))
                if pct - last_reported[0] >= 4:
                    last_reported[0] = pct
                    speed = d.get("_speed_str", "").strip()
                    label = f"正在下载媒体 ({pct}%{' · ' + speed if speed else ''})"
                    loop.call_soon_threadsafe(asyncio.create_task, progress_cb(pct, label))
        elif status == "finished":
            loop.call_soon_threadsafe(asyncio.create_task, progress_cb(96, "正在合并音视频流"))

    base_name = "audio" if audio_only else "video"
    outtmpl = str(output_dir / f"{base_name}.%(ext)s")

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": _quality_to_format_selector(quality, audio_only),
        "outtmpl": outtmpl,
        "progress_hooks": [_hook],
        "socket_timeout": 25,
        "retries": 3,
        "fragment_retries": 3,
        "http_headers": _write_netscape_cookie_header_headers(cookie, referer),
    }

    if audio_only:
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "m4a",
                "preferredquality": "96",
            }
        ]
    else:
        opts["merge_output_format"] = "mp4"

    if download_subtitles:
        opts["writesubtitles"] = True
        opts["writeautomaticsub"] = True
        opts["subtitleslangs"] = ["zh-Hans", "zh-CN", "zh", "ai-zh", "en", "en-US"]
        opts["subtitlesformat"] = "srt/vtt/best"

    def _run() -> dict[str, Any]:
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=True) or {}

    info = await asyncio.to_thread(_run)

    video_path: Path | None = None
    audio_path: Path | None = None
    subtitle_path: Path | None = None

    if audio_only:
        for ext in ("m4a", "mp3", "webm", "opus", "ogg"):
            cand = output_dir / f"audio.{ext}"
            if cand.exists():
                audio_path = cand
                break
    else:
        for ext in ("mp4", "mkv", "webm"):
            cand = output_dir / f"video.{ext}"
            if cand.exists():
                video_path = cand
                break

    # Locate downloaded subtitle file (prefer Chinese SRT/VTT)
    sub_candidates = sorted(
        list(output_dir.glob("*.srt")) + list(output_dir.glob("*.vtt")),
        key=lambda p: (0 if "zh" in p.name.lower() else 1, 0 if p.suffix == ".srt" else 1),
    )
    if sub_candidates:
        subtitle_path = sub_candidates[0]
        # Normalize canonical copy at subtitle.srt / subtitle.vtt for consistent storage layout
        canonical_sub = output_dir / f"subtitle{subtitle_path.suffix}"
        if subtitle_path != canonical_sub and not canonical_sub.exists():
            try:
                subtitle_path.rename(canonical_sub)
                subtitle_path = canonical_sub
            except OSError:
                pass

    primary = audio_path if audio_only else video_path
    file_size = primary.stat().st_size if primary and primary.exists() else 0
    height = info.get("height")
    resolution = f"{height}p" if height else ("audio" if audio_only else quality)

    return MediaDownloadOutput(
        video_path=video_path,
        audio_path=audio_path,
        subtitle_path=subtitle_path,
        resolution=resolution,
        file_size_bytes=file_size,
    )
