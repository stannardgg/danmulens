from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
import httpx

from app.services.crawlers.base import (
    BasePlatformAdapter,
    DEFAULT_USER_AGENT,
    MediaDownloadOutput,
    PagePart,
    ProbeResult,
    ProgressCallback,
    polite_get,
)
from app.services.crawlers.ytdlp_wrapper import ytdlp_download_media

_BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
_AV_RE = re.compile(r"(?:video/)?av(\d+)", re.IGNORECASE)
_EP_RE = re.compile(r"bangumi/play/ep(\d+)", re.IGNORECASE)
_SS_RE = re.compile(r"bangumi/play/ss(\d+)", re.IGNORECASE)
_B23_RE = re.compile(r"https?://(?:b23\.tv|bili2233\.cn)/\S+", re.IGNORECASE)

# Bilibili WBI mixin index table
_MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]


# ---------------------------------------------------------------------------
# Pure-Python Protobuf Wire Decoder for Bilibili DmSegMobileReply (seg.so)
# Zero compiled .proto dependencies needed!
# ---------------------------------------------------------------------------
def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    length = len(buf)
    while pos < length:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
    return result, pos


def _skip_field(buf: bytes, pos: int, wire_type: int) -> int:
    if wire_type == 0:
        _, pos = _read_varint(buf, pos)
        return pos
    if wire_type == 1:
        return pos + 8
    if wire_type == 2:
        size, pos = _read_varint(buf, pos)
        return pos + size
    if wire_type == 5:
        return pos + 4
    return len(buf)


def _decode_danmaku_elem(buf: bytes) -> dict | None:
    """
    Decode Bilibili DanmakuElem protobuf message:
      1: id (int64)
      2: progress (int32, ms)
      3: mode (int32)
      4: fontsize (int32)
      5: color (uint32)
      6: midHash (string)
      7: content (string)
      8: ctime (int64)
      9: weight (int32)
    """
    pos = 0
    length = len(buf)
    progress_ms = 0
    mode = 1
    color_int = 0xFFFFFF
    mid_hash = ""
    content = ""
    ctime = 0

    while pos < length:
        tag, pos = _read_varint(buf, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07

        if field_num == 2 and wire_type == 0:
            progress_ms, pos = _read_varint(buf, pos)
        elif field_num == 3 and wire_type == 0:
            mode, pos = _read_varint(buf, pos)
        elif field_num == 5 and wire_type == 0:
            color_int, pos = _read_varint(buf, pos)
        elif field_num == 6 and wire_type == 2:
            size, pos = _read_varint(buf, pos)
            mid_hash = buf[pos : pos + size].decode("utf-8", errors="replace")
            pos += size
        elif field_num == 7 and wire_type == 2:
            size, pos = _read_varint(buf, pos)
            content = buf[pos : pos + size].decode("utf-8", errors="replace")
            pos += size
        elif field_num == 8 and wire_type == 0:
            ctime, pos = _read_varint(buf, pos)
        else:
            pos = _skip_field(buf, pos, wire_type)

    if not content:
        return None
    return {
        "time_sec": round(progress_ms / 1000.0, 2),
        "text": content,
        "mode": mode,
        "color": f"#{color_int & 0xFFFFFF:06X}",
        "user_hash": mid_hash,
        "ctime": ctime,
    }


def decode_bilibili_seg_so(payload: bytes) -> list[dict]:
    """Decode Bilibili DmSegMobileReply protobuf binary into list of Danmaku dicts."""
    items: list[dict] = []
    pos = 0
    length = len(payload)
    while pos < length:
        tag, pos = _read_varint(payload, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if field_num == 1 and wire_type == 2:
            size, pos = _read_varint(payload, pos)
            elem = _decode_danmaku_elem(payload[pos : pos + size])
            pos += size
            if elem:
                items.append(elem)
        else:
            pos = _skip_field(payload, pos, wire_type)
    return items


def parse_bilibili_xml_danmaku(xml_text: str) -> list[dict]:
    """Fallback parser for legacy Bilibili comment XML (<d p='time,mode,size,color,ctime,pool,midHash,dmid'>text</d>)."""
    items: list[dict] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    for elem in root.findall("d"):
        text = (elem.text or "").strip()
        if not text:
            continue
        p = (elem.attrib.get("p") or "").split(",")
        try:
            time_sec = round(float(p[0]), 2) if len(p) > 0 else 0.0
            mode = int(p[1]) if len(p) > 1 else 1
            color_int = int(p[3]) if len(p) > 3 else 0xFFFFFF
            ctime = int(p[4]) if len(p) > 4 else 0
            mid_hash = p[6] if len(p) > 6 else ""
        except ValueError:
            time_sec, mode, color_int, ctime, mid_hash = 0.0, 1, 0xFFFFFF, 0, ""

        items.append(
            {
                "time_sec": time_sec,
                "text": text,
                "mode": mode,
                "color": f"#{color_int & 0xFFFFFF:06X}",
                "user_hash": mid_hash,
                "ctime": ctime,
            }
        )
    return items


def _json_or_raise(resp: httpx.Response, what: str) -> dict:
    """Parse a Bilibili API JSON response, turning risk-control HTML pages into readable errors."""
    if resp.status_code == 412:
        raise ValueError(
            f"{what}失败：B站返回 HTTP 412（触发风控，当前 IP 被临时限制）。"
            "请稍等一段时间后重试，或在「设置 -> 站点凭证」中填写已登录的 Cookie。"
        )
    try:
        return resp.json()
    except ValueError as exc:
        snippet = resp.text[:80].replace("\n", " ")
        raise ValueError(
            f"{what}失败：B站返回非 JSON 内容（HTTP {resp.status_code}）：{snippet}"
        ) from exc


class BilibiliAdapter(BasePlatformAdapter):
    platform_name = "bilibili"
    supports_danmaku = True

    def __init__(self) -> None:
        self._wbi_keys: tuple[str, str] | None = None
        self._wbi_fetched_at: float = 0.0

    def can_handle(self, url: str) -> bool:
        low = (url or "").lower()
        return any(
            host in low
            for host in ("bilibili.com", "b23.tv", "bili2233.cn")
        ) or bool(_BV_RE.fullmatch((url or "").strip()))

    def _build_headers(self, cookie: str = "") -> dict[str, str]:
        headers = {
            "User-Agent": DEFAULT_USER_AGENT,
            "Referer": "https://www.bilibili.com/",
            "Origin": "https://www.bilibili.com",
        }
        if cookie:
            headers["Cookie"] = cookie.strip()
        return headers

    async def _get_wbi_keys(self, client: httpx.AsyncClient) -> tuple[str, str]:
        now = time.time()
        if self._wbi_keys and (now - self._wbi_fetched_at) < 3600:
            return self._wbi_keys
        try:
            resp = await polite_get(client, "https://api.bilibili.com/x/web-interface/nav")
            data = resp.json().get("data", {}) or {}
        except Exception:
            # WBI keys are optional (unsigned requests still work); never fail the danmaku crawl here
            return ("", "")
        wbi_img = data.get("wbi_img", {})
        img_url = wbi_img.get("img_url", "")
        sub_url = wbi_img.get("sub_url", "")
        img_key = img_url.rsplit("/", 1)[-1].split(".")[0] if img_url else ""
        sub_key = sub_url.rsplit("/", 1)[-1].split(".")[0] if sub_url else ""
        if img_key and sub_key:
            self._wbi_keys = (img_key, sub_key)
            self._wbi_fetched_at = now
            return self._wbi_keys
        return ("", "")

    def _sign_wbi(self, params: dict, img_key: str, sub_key: str) -> dict:
        if not img_key or not sub_key:
            return params
        raw = img_key + sub_key
        mixin_key = "".join(raw[i] for i in _MIXIN_KEY_ENC_TAB if i < len(raw))[:32]
        signed = dict(params)
        signed["wts"] = int(time.time())
        signed = dict(sorted(signed.items()))
        cleaned = {
            k: "".join(ch for ch in str(v) if ch not in "!'()*")
            for k, v in signed.items()
        }
        query = urllib.parse.urlencode(cleaned)
        signed["w_rid"] = hashlib.md5((query + mixin_key).encode("utf-8")).hexdigest()
        return signed

    async def _resolve_short_url(self, client: httpx.AsyncClient, url: str) -> str:
        if _B23_RE.match(url.strip()):
            resp = await client.get(url.strip(), follow_redirects=True)
            return str(resp.url)
        return url.strip()

    async def probe(self, url: str, *, cookie: str = "") -> ProbeResult:
        raw_url = url.strip()
        if _BV_RE.fullmatch(raw_url):
            raw_url = f"https://www.bilibili.com/video/{raw_url}"

        async with httpx.AsyncClient(headers=self._build_headers(cookie), timeout=20.0, follow_redirects=True) as client:
            resolved_url = await self._resolve_short_url(client, raw_url)

            # Check Bangumi (ep / ss)
            ep_match = _EP_RE.search(resolved_url)
            ss_match = _SS_RE.search(resolved_url)
            if ep_match or ss_match:
                params = {"ep_id": ep_match.group(1)} if ep_match else {"season_id": ss_match.group(1)}
                resp = await polite_get(
                    client, "https://api.bilibili.com/pgc/view/web/season", params=params
                )
                payload = _json_or_raise(resp, "B站番剧解析")
                if payload.get("code") != 0:
                    raise ValueError(f"B站番剧解析失败: {payload.get('message', '未知错误')}")
                res = payload["result"]
                episodes = res.get("episodes", [])
                target_ep = episodes[0] if episodes else {}
                if ep_match:
                    for ep in episodes:
                        if str(ep.get("id")) == ep_match.group(1):
                            target_ep = ep
                            break
                cid = str(target_ep.get("cid", ""))
                bvid = str(target_ep.get("bvid", "")) or f"ep{target_ep.get('id', '')}"
                parts = [
                    PagePart(
                        page=idx + 1,
                        cid=str(ep.get("cid", "")),
                        title=ep.get("long_title") or ep.get("title") or f"第{idx + 1}集",
                        duration_sec=int((ep.get("duration") or 0) // 1000),
                    )
                    for idx, ep in enumerate(episodes[:50])
                ]
                return ProbeResult(
                    platform="bilibili",
                    video_uid=bvid,
                    source_url=resolved_url,
                    title=f"{res.get('title', '')} {target_ep.get('long_title', '')}".strip(),
                    author=res.get("up_info", {}).get("uname", "Bilibili 番剧"),
                    cover_url=target_ep.get("cover") or res.get("cover", ""),
                    duration_sec=int((target_ep.get("duration") or 0) // 1000),
                    supports_danmaku=bool(cid),
                    estimated_danmaku_count=res.get("stat", {}).get("danmakus"),
                    available_qualities=["1080p", "720p", "480p"],
                    available_subtitles=["zh-CN"],
                    parts=parts,
                    extra={"cid": cid, "bvid": bvid},
                )

            # Standard BV / AV video
            bv_match = _BV_RE.search(resolved_url)
            av_match = _AV_RE.search(resolved_url)
            if not bv_match and not av_match:
                raise ValueError("未能从该 Bilibili 链接中提取 BV 号或 AV 号")

            params = {"bvid": bv_match.group(1)} if bv_match else {"aid": av_match.group(1)}
            resp = await polite_get(
                client, "https://api.bilibili.com/x/web-interface/view", params=params
            )
            payload = _json_or_raise(resp, "B站视频解析")
            if payload.get("code") != 0:
                raise ValueError(f"B站视频解析失败: {payload.get('message', '视频可能已失效或需登录')}")

            data = payload["data"]
            pages = data.get("pages") or []
            parsed_q = urllib.parse.parse_qs(urllib.parse.urlparse(resolved_url).query)
            selected_p = int(parsed_q.get("p", ["1"])[0]) if parsed_q.get("p", ["1"])[0].isdigit() else 1
            selected_page = pages[selected_p - 1] if 0 < selected_p <= len(pages) else (pages[0] if pages else {})
            cid = str(selected_page.get("cid") or data.get("cid") or "")
            duration = int(selected_page.get("duration") or data.get("duration") or 0)

            parts = [
                PagePart(
                    page=int(p.get("page", idx + 1)),
                    cid=str(p.get("cid", "")),
                    title=p.get("part") or f"P{idx + 1}",
                    duration_sec=int(p.get("duration") or 0),
                )
                for idx, p in enumerate(pages)
            ]

            sub_langs = []
            subtitle_info = data.get("subtitle", {}).get("list", [])
            for sub in subtitle_info:
                lan = sub.get("lan") or sub.get("lan_doc")
                if lan:
                    sub_langs.append(lan)

            return ProbeResult(
                platform="bilibili",
                video_uid=str(data.get("bvid") or f"av{data.get('aid')}"),
                source_url=resolved_url,
                title=str(data.get("title") or "Bilibili 视频"),
                author=str(data.get("owner", {}).get("name") or ""),
                cover_url=str(data.get("pic") or ""),
                duration_sec=duration,
                supports_danmaku=bool(cid),
                estimated_danmaku_count=data.get("stat", {}).get("danmaku"),
                available_qualities=["4k", "1080p", "720p", "480p"] if cookie else ["720p", "480p", "1080p"],
                available_subtitles=sub_langs,
                parts=parts,
                extra={
                    "cid": cid,
                    "aid": data.get("aid"),
                    "bvid": data.get("bvid"),
                    "selected_part": selected_p,
                },
            )

    async def fetch_danmaku(
        self,
        probe_result: ProbeResult,
        *,
        cookie: str = "",
        part_index: int = 1,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        cid = str(probe_result.extra.get("cid") or "")
        if probe_result.parts and 1 <= part_index <= len(probe_result.parts):
            cid = probe_result.parts[part_index - 1].cid or cid
        if not cid:
            return []

        duration = max(60, probe_result.duration_sec or 360)
        # Bilibili seg.so splits danmaku into 6-minute (360s) segments
        num_segments = max(1, min(60, math.ceil(duration / 360.0)))
        all_items: list[dict] = []

        async with httpx.AsyncClient(headers=self._build_headers(cookie), timeout=20.0, follow_redirects=True) as client:
            img_key, sub_key = await self._get_wbi_keys(client)

            # 1. Primary path: Segmented Protobuf API (dm/web/seg.so)
            for seg_idx in range(1, num_segments + 1):
                if progress_cb:
                    pct = int((seg_idx - 1) / num_segments * 85)
                    await progress_cb(pct, f"抓取 B站 Protobuf 弹幕分段 {seg_idx}/{num_segments}")
                try:
                    params = {"type": 1, "oid": cid, "segment_index": seg_idx}
                    signed = self._sign_wbi(params, img_key, sub_key) if img_key else params
                    resp = await polite_get(
                        client, "https://api.bilibili.com/x/v2/dm/web/seg.so", params=signed
                    )
                    if resp.status_code == 200 and resp.content:
                        # Guard against JSON error returned instead of protobuf binary
                        if resp.content[:1] != b"{":
                            seg_items = decode_bilibili_seg_so(resp.content)
                            all_items.extend(seg_items)
                except Exception:
                    continue

            # 2. Automatic fallback: Legacy XML endpoint if Protobuf returned nothing
            if not all_items:
                if progress_cb:
                    await progress_cb(88, "Protobuf 分段无返回，自动降级至 B站 XML 弹幕接口")
                for xml_url in (
                    f"https://api.bilibili.com/x/v1/dm/list.so?oid={cid}",
                    f"https://comment.bilibili.com/{cid}.xml",
                ):
                    try:
                        resp = await polite_get(client, xml_url)
                        if resp.status_code == 200 and "<d " in resp.text:
                            all_items = parse_bilibili_xml_danmaku(resp.text)
                            if all_items:
                                break
                    except Exception:
                        continue

        if progress_cb:
            await progress_cb(100, f"弹幕抓取完成，共 {len(all_items)} 条原始弹幕")

        all_items.sort(key=lambda x: x["time_sec"])
        return all_items

    async def fetch_platform_subtitle_bcc(
        self,
        probe_result: ProbeResult,
        output_dir: Path,
        *,
        cookie: str = "",
    ) -> Path | None:
        """Fetch Bilibili CC / AI subtitles (BCC JSON) when available, saving as SRT."""
        cid = probe_result.extra.get("cid")
        bvid = probe_result.extra.get("bvid")
        if not cid or not bvid:
            return None
        try:
            async with httpx.AsyncClient(headers=self._build_headers(cookie), timeout=15.0) as client:
                img_key, sub_key = await self._get_wbi_keys(client)
                params = self._sign_wbi({"bvid": bvid, "cid": cid}, img_key, sub_key)
                resp = await polite_get(client, "https://api.bilibili.com/x/player/wbi/v2", params=params)
                data = resp.json().get("data", {})
                subs = data.get("subtitle", {}).get("subtitles", []) or []
                if not subs:
                    return None
                # Prefer zh-CN / ai-zh
                subs.sort(key=lambda s: 0 if "zh" in str(s.get("lan", "")).lower() else 1)
                sub_url = subs[0].get("subtitle_url", "")
                if sub_url.startswith("//"):
                    sub_url = "https:" + sub_url
                if not sub_url:
                    return None
                sub_resp = await polite_get(client, sub_url)
                body = sub_resp.json().get("body", [])
                if not body:
                    return None
                srt_lines = []
                for idx, seg in enumerate(body, 1):
                    start = _sec_to_srt(float(seg.get("from", 0)))
                    end = _sec_to_srt(float(seg.get("to", 0)))
                    content = str(seg.get("content", "")).strip()
                    if content:
                        srt_lines.append(f"{idx}\n{start} --> {end}\n{content}\n")
                if srt_lines:
                    out = output_dir / "subtitle.srt"
                    out.write_text("\n".join(srt_lines), encoding="utf-8")
                    return out
        except Exception:
            return None
        return None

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
        result = await ytdlp_download_media(
            probe_result.source_url,
            output_dir,
            quality=quality,
            audio_only=audio_only,
            download_subtitles=download_subtitles,
            cookie=cookie,
            referer="https://www.bilibili.com/",
            progress_cb=progress_cb,
        )
        if download_subtitles and result.subtitle_path is None:
            bcc_sub = await self.fetch_platform_subtitle_bcc(probe_result, output_dir, cookie=cookie)
            if bcc_sub:
                result.subtitle_path = bcc_sub
        return result


def _sec_to_srt(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{min(999, ms):03d}"
