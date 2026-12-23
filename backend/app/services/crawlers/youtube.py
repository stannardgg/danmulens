from __future__ import annotations

import asyncio
import json
import re
import tempfile
from pathlib import Path
import yt_dlp

from app.services.crawlers.base import (
    BasePlatformAdapter,
    MediaDownloadOutput,
    ProbeResult,
    ProgressCallback,
)
from app.services.crawlers.ytdlp_wrapper import ytdlp_download_media, ytdlp_extract_info

_TS_RE = re.compile(r"(?:^|\s)(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\s|$)")


def _parse_comment_timestamp(text: str) -> float | None:
    m = _TS_RE.search(text)
    if not m:
        return None
    h = int(m.group(1) or 0)
    mins = int(m.group(2))
    secs = int(m.group(3))
    return float(h * 3600 + mins * 60 + secs)


class YouTubeAdapter(BasePlatformAdapter):
    platform_name = "youtube"
    supports_danmaku = True  # Live Chat Replay + timestamped top comments

    def can_handle(self, url: str) -> bool:
        low = (url or "").lower()
        return any(h in low for h in ("youtube.com", "youtu.be"))

    async def probe(self, url: str, *, cookie: str = "") -> ProbeResult:
        info = await ytdlp_extract_info(url, cookie=cookie)
        subtitles = list((info.get("subtitles") or {}).keys())
        auto_subs = list((info.get("automatic_captions") or {}).keys())
        has_live_chat = "live_chat" in subtitles or "live_chat" in auto_subs
        all_subs = [s for s in dict.fromkeys(subtitles + auto_subs) if s != "live_chat"][:8]

        qualities = []
        for fmt in info.get("formats") or []:
            h = fmt.get("height")
            if h in (2160, 1080, 720, 480, 360):
                label = "4k" if h == 2160 else f"{h}p"
                if label not in qualities:
                    qualities.append(label)
        if not qualities:
            qualities = ["1080p", "720p", "480p"]

        return ProbeResult(
            platform="youtube",
            video_uid=str(info.get("id") or "yt_unknown"),
            source_url=str(info.get("webpage_url") or url),
            title=str(info.get("title") or "YouTube Video"),
            author=str(info.get("uploader") or info.get("channel") or ""),
            cover_url=str(info.get("thumbnail") or ""),
            duration_sec=int(info.get("duration") or 0),
            supports_danmaku=True,
            estimated_danmaku_count=info.get("comment_count"),
            available_qualities=qualities,
            available_subtitles=all_subs,
            extra={"has_live_chat": has_live_chat},
        )

    async def fetch_danmaku(
        self,
        probe_result: ProbeResult,
        *,
        cookie: str = "",
        part_index: int = 1,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """
        Extract YouTube Live Chat Replay if available; otherwise extract top comments
        with embedded timestamps (MM:SS) as timeline danmaku signals.
        """
        items: list[dict] = []
        if progress_cb:
            await progress_cb(20, "正在检索 YouTube Live Chat 回放与高赞时间轴评论")

        def _extract() -> list[dict]:
            collected: list[dict] = []
            with tempfile.TemporaryDirectory() as tmp:
                opts: dict = {
                    "quiet": True,
                    "no_warnings": True,
                    "skip_download": True,
                    "noplaylist": True,
                    "writesubtitles": True,
                    "subtitleslangs": ["live_chat"],
                    "outtmpl": str(Path(tmp) / "yt.%(ext)s"),
                    "getcomments": not probe_result.extra.get("has_live_chat"),
                    "extractor_args": {"youtube": {"max_comments": ["150", "all", "0", "0"]}},
                }
                if cookie:
                    opts["http_headers"] = {"Cookie": cookie}
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(probe_result.source_url, download=True) or {}

                # 1. Check Live Chat JSONL
                chat_files = list(Path(tmp).glob("*.live_chat.json"))
                if chat_files:
                    for line in chat_files[0].read_text(encoding="utf-8", errors="ignore").splitlines():
                        try:
                            obj = json.loads(line)
                            action = obj.get("replayChatItemAction", {})
                            offset_ms = int(action.get("videoOffsetTimeMsec", 0))
                            for act in action.get("actions", []):
                                renderer = (
                                    act.get("addChatItemAction", {})
                                    .get("item", {})
                                    .get("liveChatTextMessageRenderer", {})
                                )
                                runs = renderer.get("message", {}).get("runs", [])
                                msg_text = "".join(r.get("text", "") for r in runs).strip()
                                author = renderer.get("authorExternalChannelId", "")
                                if msg_text and offset_ms >= 0:
                                    collected.append(
                                        {
                                            "time_sec": round(offset_ms / 1000.0, 2),
                                            "text": msg_text,
                                            "mode": 1,
                                            "color": "#FFFFFF",
                                            "user_hash": author[:12],
                                        }
                                    )
                        except Exception:
                            continue

                # 2. Fallback: timestamped high-like comments
                if not collected:
                    for c in info.get("comments") or []:
                        txt = str(c.get("text") or "").strip()
                        if not txt:
                            continue
                        ts = _parse_comment_timestamp(txt)
                        if ts is None:
                            ts = 0.0
                        collected.append(
                            {
                                "time_sec": round(ts, 2),
                                "text": txt.replace("\n", " ")[:200],
                                "mode": 1,
                                "color": "#FFFFFF",
                                "user_hash": str(c.get("author_id") or "")[:12],
                            }
                        )
            return collected

        try:
            items = await asyncio.to_thread(_extract)
        except Exception:
            items = []

        if progress_cb:
            await progress_cb(100, f"YouTube 互动流提取完成，共 {len(items)} 条")

        items.sort(key=lambda x: x["time_sec"])
        return items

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
