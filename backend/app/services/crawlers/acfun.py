from __future__ import annotations

import json
import re
from pathlib import Path
import httpx

from app.services.crawlers.base import (
    BasePlatformAdapter,
    DEFAULT_USER_AGENT,
    MediaDownloadOutput,
    ProbeResult,
    ProgressCallback,
    polite_get,
)
from app.services.crawlers.ytdlp_wrapper import ytdlp_download_media, ytdlp_extract_info

_AC_RE = re.compile(r"ac(\d+)", re.IGNORECASE)
_VIDEO_INFO_RE = re.compile(r"window\.pageInfo\s*=\s*window\.videoInfo\s*=\s*(\{.*?\});", re.DOTALL)


class AcFunAdapter(BasePlatformAdapter):
    platform_name = "acfun"
    supports_danmaku = True

    def can_handle(self, url: str) -> bool:
        return "acfun.cn" in (url or "").lower()

    async def probe(self, url: str, *, cookie: str = "") -> ProbeResult:
        headers = {"User-Agent": DEFAULT_USER_AGENT, "Referer": "https://www.acfun.cn/"}
        if cookie:
            headers["Cookie"] = cookie

        vid_id = ""
        title = "AcFun 视频"
        author = ""
        cover = ""
        duration = 0
        danmaku_video_id = ""

        async with httpx.AsyncClient(headers=headers, timeout=20.0, follow_redirects=True) as client:
            resp = await polite_get(client, url)
            m = _VIDEO_INFO_RE.search(resp.text)
            if m:
                try:
                    info = json.loads(m.group(1))
                    vid_id = f"ac{info.get('dougaId', '')}"
                    title = str(info.get("title") or title)
                    author = str((info.get("user") or {}).get("name") or "")
                    cover = str(info.get("coverUrl") or "")
                    current = info.get("currentVideoInfo") or {}
                    duration = int((current.get("durationMillis") or 0) // 1000)
                    danmaku_video_id = str(current.get("id") or "")
                except json.JSONDecodeError:
                    pass

        if not vid_id:
            ac_m = _AC_RE.search(url)
            vid_id = f"ac{ac_m.group(1)}" if ac_m else "acfun_video"
            try:
                info = await ytdlp_extract_info(url, cookie=cookie, referer="https://www.acfun.cn/")
                title = str(info.get("title") or title)
                author = str(info.get("uploader") or author)
                cover = str(info.get("thumbnail") or cover)
                duration = int(info.get("duration") or duration)
            except Exception:
                pass

        return ProbeResult(
            platform="acfun",
            video_uid=vid_id,
            source_url=url,
            title=title,
            author=author,
            cover_url=cover,
            duration_sec=duration,
            supports_danmaku=bool(danmaku_video_id),
            available_qualities=["1080p", "720p", "480p"],
            extra={"video_id": danmaku_video_id},
        )

    async def fetch_danmaku(
        self,
        probe_result: ProbeResult,
        *,
        cookie: str = "",
        part_index: int = 1,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        video_id = probe_result.extra.get("video_id")
        if not video_id:
            return []

        headers = {"User-Agent": DEFAULT_USER_AGENT, "Referer": "https://www.acfun.cn/"}
        if cookie:
            headers["Cookie"] = cookie

        items: list[dict] = []
        if progress_cb:
            await progress_cb(30, "正在抓取 AcFun 弹幕流")

        try:
            async with httpx.AsyncClient(headers=headers, timeout=20.0) as client:
                resp = await client.post(
                    "https://www.acfun.cn/rest/pc-direct/new-danmaku/list",
                    data={"videoId": video_id, "lastFetchId": "0", "lastFetchTime": "0", "count": "2000"},
                )
                data = resp.json()
                for dm in data.get("added", []) or []:
                    body = str(dm.get("body") or "").strip()
                    if not body:
                        continue
                    pos_ms = int(dm.get("position") or 0)
                    color_int = int(dm.get("color") or 0xFFFFFF)
                    items.append(
                        {
                            "time_sec": round(pos_ms / 1000.0, 2),
                            "text": body,
                            "mode": int(dm.get("mode") or 1),
                            "color": f"#{color_int & 0xFFFFFF:06X}",
                            "user_hash": str(dm.get("userId") or ""),
                        }
                    )
        except Exception:
            pass

        if progress_cb:
            await progress_cb(100, f"AcFun 弹幕抓取完成，共 {len(items)} 条")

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
            referer="https://www.acfun.cn/",
            progress_cb=progress_cb,
        )
