from __future__ import annotations

import csv
import io
from pathlib import Path


def _format_ass_time(seconds: float) -> str:
    sec = max(0.0, float(seconds))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _hex_to_ass_bgr(color_hex: str) -> str:
    raw = (color_hex or "#FFFFFF").strip().lstrip("#")
    if len(raw) != 6:
        return "FFFFFF"
    try:
        r, g, b = raw[0:2], raw[2:4], raw[4:6]
        int(raw, 16)
        return f"{b}{g}{r}".upper()
    except ValueError:
        return "FFFFFF"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", " ")


def export_danmaku_to_ass(
    danmaku_items: list[dict],
    output_path: Path,
    *,
    title: str = "DanmuLens Danmaku",
    play_res_x: int = 1920,
    play_res_y: int = 1080,
    font_size: int = 40,
    scroll_duration: float = 10.0,
) -> Path:
    """
    Generate an ASS subtitle file mountable directly in VLC / IINA / mpv,
    with simple collision-avoiding scroll tracks and repeat-count badge for clustered danmaku.
    """
    header = f"""[Script Info]
Title: {title}
ScriptType: v4.00+
Collisions: Normal
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Scroll,PingFang SC,{font_size},&H20FFFFFF,&H20FFFFFF,&H60000000,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,20,1
Style: Top,PingFang SC,{font_size},&H20FFFFFF,&H20FFFFFF,&H60000000,&H80000000,1,0,0,0,100,100,0,0,1,2,1,8,20,20,20,1
Style: Bottom,PingFang SC,{font_size},&H20FFFFFF,&H20FFFFFF,&H60000000,&H80000000,1,0,0,0,100,100,0,0,1,2,1,2,20,20,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    num_tracks = max(8, int((play_res_y * 0.72) // (font_size + 10)))
    track_free_at = [0.0] * num_tracks
    lines = [header]

    ordered = sorted(danmaku_items, key=lambda x: float(x.get("time_sec", 0.0)))
    for item in ordered:
        start = float(item.get("time_sec", 0.0))
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        repeat_count = int(item.get("repeat_count", 1))
        if repeat_count > 1:
            text = f"{text} [x{repeat_count}]"

        mode = int(item.get("mode", 1))
        bgr = _hex_to_ass_bgr(str(item.get("color", "#FFFFFF")))
        escaped = _escape_ass_text(text)

        if mode == 5:
            # Top fixed
            end = start + 4.5
            lines.append(
                f"Dialogue: 1,{_format_ass_time(start)},{_format_ass_time(end)},Top,,0,0,0,,{{\\c&H{bgr}&}}{escaped}\n"
            )
        elif mode == 4:
            # Bottom fixed
            end = start + 4.5
            lines.append(
                f"Dialogue: 1,{_format_ass_time(start)},{_format_ass_time(end)},Bottom,,0,0,0,,{{\\c&H{bgr}&}}{escaped}\n"
            )
        else:
            # Scroll right-to-left with track allocation
            chosen_track = 0
            for idx, free_t in enumerate(track_free_at):
                if free_t <= start:
                    chosen_track = idx
                    break
            else:
                chosen_track = min(range(num_tracks), key=lambda i: track_free_at[i])

            y = 48 + chosen_track * (font_size + 10)
            text_width_est = max(120, int(len(text) * font_size * 0.75))
            end = start + scroll_duration
            # Mark track occupied until tail clears entry margin
            track_free_at[chosen_track] = start + min(scroll_duration * 0.45, max(1.8, text_width_est / 260.0))
            x1 = play_res_x + text_width_est // 2
            x2 = -text_width_est // 2
            lines.append(
                f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},Scroll,,0,0,0,,{{\\move({x1},{y},{x2},{y})\\c&H{bgr}&}}{escaped}\n"
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("".join(lines), encoding="utf-8-sig")
    return output_path


def export_danmaku_to_csv_bytes(danmaku_items: list[dict]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["time_sec", "time_formatted", "text", "repeat_count", "window_span_sec", "is_clustered", "info_score", "color", "user_hash"])
    for item in danmaku_items:
        t = float(item.get("time_sec", 0.0))
        mm = int(t // 60)
        ss = int(t % 60)
        writer.writerow([
            round(t, 2),
            f"{mm:02d}:{ss:02d}",
            item.get("text", ""),
            item.get("repeat_count", 1),
            item.get("window_span_sec", 0.0),
            item.get("is_clustered", False),
            item.get("info_score", ""),
            item.get("color", "#FFFFFF"),
            item.get("user_hash", ""),
        ])
    return buf.getvalue().encode("utf-8-sig")
