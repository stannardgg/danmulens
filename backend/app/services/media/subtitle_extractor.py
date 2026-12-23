from __future__ import annotations

import json
import re
from pathlib import Path

_TIME_LINE_RE = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{1,3})"
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _to_seconds(h: str | None, m: str, s: str, ms: str) -> float:
    hours = int(h) if h else 0
    millis = int(ms.ljust(3, "0")[:3])
    return round(hours * 3600 + int(m) * 60 + int(s) + millis / 1000.0, 2)


def parse_subtitle_file(subtitle_path: Path) -> list[dict]:
    """
    Parse .srt or .vtt subtitle file into standardized transcript segments:
    [{"start_sec": 0.0, "end_sec": 3.5, "text": "..."}]
    """
    if not subtitle_path.exists():
        return []

    raw = subtitle_path.read_text(encoding="utf-8", errors="ignore")
    # Support JSON/BCC subtitle if saved as .json
    if subtitle_path.suffix.lower() == ".json":
        try:
            data = json.loads(raw)
            body = data.get("body", data if isinstance(data, list) else [])
            return [
                {
                    "start_sec": round(float(seg.get("from", seg.get("start_sec", 0))), 2),
                    "end_sec": round(float(seg.get("to", seg.get("end_sec", 0))), 2),
                    "text": str(seg.get("content", seg.get("text", ""))).strip(),
                }
                for seg in body
                if str(seg.get("content", seg.get("text", ""))).strip()
            ]
        except Exception:
            return []

    lines = raw.replace("\r\n", "\n").splitlines()
    segments: list[dict] = []
    idx = 0
    n = len(lines)

    while idx < n:
        line = lines[idx].strip()
        m = _TIME_LINE_RE.search(line)
        if not m:
            idx += 1
            continue

        start = _to_seconds(m.group(1), m.group(2), m.group(3), m.group(4))
        end = _to_seconds(m.group(5), m.group(6), m.group(7), m.group(8))
        idx += 1
        text_parts: list[str] = []
        while idx < n and lines[idx].strip() != "":
            cleaned = _HTML_TAG_RE.sub("", lines[idx].strip()).strip()
            if cleaned and not cleaned.startswith("WEBVTT") and not cleaned.startswith("Kind:"):
                text_parts.append(cleaned)
            idx += 1

        text = " ".join(text_parts).strip()
        if text:
            # Merge rolling duplicate lines common in YouTube auto-captions
            if segments and segments[-1]["text"] == text and abs(start - segments[-1]["end_sec"]) <= 1.5:
                segments[-1]["end_sec"] = max(segments[-1]["end_sec"], end)
            else:
                segments.append({"start_sec": start, "end_sec": end, "text": text})

    return segments


def save_transcript_json(segments: list[dict], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path
