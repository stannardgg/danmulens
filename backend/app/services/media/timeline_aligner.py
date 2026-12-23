from __future__ import annotations

import math
import statistics


def format_mmss(seconds: float) -> str:
    sec = max(0, int(seconds))
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def choose_bucket_size(duration_sec: int) -> int:
    """Adaptive bucket width (15~30s default, scaling smoothly for multi-hour streams)."""
    if duration_sec <= 600:
        return 15
    if duration_sec <= 2400:
        return 20
    if duration_sec <= 5400:
        return 30
    return 60


def compute_density_and_highlights(
    cleaned_danmaku: list[dict],
    duration_sec: int,
    *,
    z_threshold: float = 1.8,
) -> tuple[list[dict], list[dict]]:
    """
    Partition video timeline into uniform buckets, compute weighted danmaku density
    (respecting repeat_count from L3 folding), calculate Z-score against mean/stdev,
    and identify high-energy highlight intervals (Z >= 1.8).
    """
    if not cleaned_danmaku:
        return [], []

    max_dm_time = max(float(d.get("time_sec", 0.0)) for d in cleaned_danmaku)
    effective_duration = max(int(duration_sec or 0), int(math.ceil(max_dm_time)) + 1, 30)
    bucket_size = choose_bucket_size(effective_duration)
    num_buckets = max(1, math.ceil(effective_duration / bucket_size))

    bucket_items: list[list[dict]] = [[] for _ in range(num_buckets)]
    for item in cleaned_danmaku:
        t = max(0.0, float(item.get("time_sec", 0.0)))
        idx = min(num_buckets - 1, int(t // bucket_size))
        bucket_items[idx].append(item)

    weighted_counts = [
        sum(int(d.get("repeat_count", 1)) for d in items) for items in bucket_items
    ]
    mean_val = statistics.fmean(weighted_counts) if weighted_counts else 0.0
    stdev_val = statistics.pstdev(weighted_counts) if len(weighted_counts) > 1 else 0.0

    buckets: list[dict] = []
    highlights: list[dict] = []

    for idx, items in enumerate(bucket_items):
        start_sec = idx * bucket_size
        end_sec = min(effective_duration, (idx + 1) * bucket_size)
        w_count = weighted_counts[idx]
        unique_count = len(items)
        z_score = round((w_count - mean_val) / stdev_val, 2) if stdev_val > 0 else 0.0
        is_highlight = (z_score >= z_threshold and w_count >= 5) or (
            stdev_val > 0 and z_score >= 1.5 and w_count >= max(10, int(mean_val * 2.2))
        )

        # Rank top representative danmaku inside this bucket
        ranked = sorted(
            items,
            key=lambda d: (int(d.get("repeat_count", 1)), float(d.get("info_score", 0.5))),
            reverse=True,
        )
        top_samples = [
            {
                "text": d["text"],
                "repeat_count": int(d.get("repeat_count", 1)),
                "time_sec": d.get("time_sec", start_sec),
            }
            for d in ranked[:3]
        ]

        bucket_obj = {
            "index": idx,
            "start_sec": start_sec,
            "end_sec": end_sec,
            "label": format_mmss(start_sec),
            "count": unique_count,
            "weighted_count": w_count,
            "z_score": z_score,
            "is_highlight": is_highlight,
            "top_danmaku": top_samples,
        }
        buckets.append(bucket_obj)

        if is_highlight:
            highlights.append(
                {
                    "start_sec": start_sec,
                    "end_sec": end_sec,
                    "timecode": format_mmss(start_sec),
                    "weighted_count": w_count,
                    "z_score": z_score,
                    "top_danmaku": top_samples,
                }
            )

    # Sort highlights by peak intensity descending (keep top 12)
    highlights.sort(key=lambda h: (h["weighted_count"], h["z_score"]), reverse=True)
    return buckets, highlights[:12]


def build_aligned_timeline_blocks(
    transcript_segments: list[dict],
    cleaned_danmaku: list[dict],
    duration_sec: int,
    *,
    scope: str = "combined",
    top_k_danmaku_per_bucket: int = 6,
) -> list[dict]:
    """
    Align transcript utterances and top-K weighted/informative danmaku per time bucket:
      [05:00 - 05:30]
      【视频讲述】...
      【弹幕反应】"实测没这么低吧(x34)" | "注意看右上角室温变了！(x19)"
    Returns structured blocks ready for Direct injection or Map-Reduce chunking.
    """
    max_t = float(duration_sec or 0)
    if transcript_segments:
        max_t = max(max_t, max(float(s.get("end_sec", s.get("start_sec", 0))) for s in transcript_segments))
    if cleaned_danmaku:
        max_t = max(max_t, max(float(d.get("time_sec", 0)) for d in cleaned_danmaku))
    effective_dur = max(30, int(math.ceil(max_t)))
    bucket_size = choose_bucket_size(effective_dur)
    num_buckets = max(1, math.ceil(effective_dur / bucket_size))

    tr_buckets: list[list[str]] = [[] for _ in range(num_buckets)]
    dm_buckets: list[list[dict]] = [[] for _ in range(num_buckets)]

    if scope in ("video", "combined"):
        for seg in transcript_segments:
            t = max(0.0, float(seg.get("start_sec", 0.0)))
            idx = min(num_buckets - 1, int(t // bucket_size))
            txt = str(seg.get("text", "")).strip()
            if txt:
                tr_buckets[idx].append(txt)

    if scope in ("danmaku", "combined"):
        for dm in cleaned_danmaku:
            t = max(0.0, float(dm.get("time_sec", 0.0)))
            idx = min(num_buckets - 1, int(t // bucket_size))
            dm_buckets[idx].append(dm)

    blocks: list[dict] = []
    for idx in range(num_buckets):
        start_sec = idx * bucket_size
        end_sec = min(effective_dur, (idx + 1) * bucket_size)
        tr_text = " ".join(tr_buckets[idx]).strip()
        dms = dm_buckets[idx]

        if not tr_text and not dms:
            continue

        ranked_dms = sorted(
            dms,
            key=lambda d: (
                int(d.get("repeat_count", 1)) * 1.5 + float(d.get("info_score", 0.5)) * 4.0
            ),
            reverse=True,
        )[:top_k_danmaku_per_bucket]

        dm_parts = []
        for d in ranked_dms:
            rc = int(d.get("repeat_count", 1))
            tag = f"(x{rc})" if rc > 1 else ""
            dm_parts.append(f'"{d["text"]}{tag}"')

        lines = [f"[{format_mmss(start_sec)} - {format_mmss(end_sec)}]"]
        if tr_text and scope in ("video", "combined"):
            lines.append(f"【视频讲述】{tr_text}")
        if dm_parts and scope in ("danmaku", "combined"):
            lines.append(f"【弹幕反应】{' | '.join(dm_parts)}")

        blocks.append(
            {
                "start_sec": start_sec,
                "end_sec": end_sec,
                "text": "\n".join(lines),
            }
        )

    return blocks


def format_highlights_for_prompt(highlights: list[dict]) -> str:
    if not highlights:
        return "（暂无显著高能弹幕峰值数据）"
    lines = []
    for h in highlights[:8]:
        samples = "、".join(
            f"{d['text']}(x{d['repeat_count']})" if d.get("repeat_count", 1) > 1 else d["text"]
            for d in h.get("top_danmaku", [])
        )
        lines.append(
            f"- [{h['timecode']}] 热度权重 {h['weighted_count']} (Z={h['z_score']}): {samples}"
        )
    return "\n".join(lines)
