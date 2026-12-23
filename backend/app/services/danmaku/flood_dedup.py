from __future__ import annotations

from collections import deque
from difflib import SequenceMatcher
import re


_PURE_EMOTION_RE = re.compile(
    r"^(?:哈+|笑死|笑死我了|草+|awsl|太强了|牛逼|牛哇|离谱|好家伙|泪目|破防了|绷不住了|绝了|神作|233+|666+|www+|ooo+|哇+|啊+|哦+|呜呜+|好耶|nb|tql|yyds|giegie|？+|\?+|！+|!+)$",
    re.IGNORECASE,
)


def text_similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    # Fast length-ratio short-circuit before SequenceMatcher
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if len(shorter) / len(longer) < 0.6:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def is_pure_emotion_text(canonical: str) -> bool:
    return bool(_PURE_EMOTION_RE.match(canonical))


def run_l3_anti_flood_and_fold(
    items: list[dict],
    rules_config: dict,
) -> tuple[list[dict], list[dict], dict[str, int]]:
    """
    L3 Anti-Flood & Sliding-Window Group Repeat Folding:
    1. Same-sender flood limit: if same user_hash sends > max_similar similar messages
       within user_window_sec (default 10s), drop the spam copies.
    2. Group repeat folding: within group_window_sec (default 15s), merge identical or
       highly similar (>= 0.82) messages into 1 representative item preserving repeat_count,
       window_span_sec, and is_clustered=True.
    """
    ordered = sorted(items, key=lambda x: float(x.get("time_sec", 0.0)))
    blocked: list[dict] = []
    same_user_blocked = 0
    group_folded_count = 0
    emotion_cluster_dropped = 0

    # --- Step 3.1: Same-sender flood detection ---
    enable_user_flood = rules_config.get("l3_same_user_flood", True)
    user_window = float(rules_config.get("l3_user_window_sec", 10.0))
    user_max_similar = int(rules_config.get("l3_user_max_similar", 3))
    user_sim_threshold = float(rules_config.get("l3_user_similarity", 0.8))

    after_user_flood: list[dict] = []
    # Map user_hash -> deque of (time_sec, canonical)
    user_recent: dict[str, deque[tuple[float, str]]] = {}

    for item in ordered:
        t = float(item.get("time_sec", 0.0))
        canon = str(item.get("canonical", ""))
        uid = str(item.get("user_hash", "") or "")

        if enable_user_flood and uid:
            q = user_recent.setdefault(uid, deque())
            while q and (t - q[0][0]) > user_window:
                q.popleft()
            similar_hits = sum(
                1 for _, prev_c in q if text_similarity(canon, prev_c) >= user_sim_threshold
            )
            if similar_hits >= user_max_similar:
                same_user_blocked += 1
                blocked.append(
                    {
                        "time_sec": t,
                        "text": item.get("raw_text", item.get("text", "")),
                        "user_hash": uid,
                        "category": "same_user_flood_blocked",
                        "reason": f"同发送者在 {int(user_window)}s 内高频重复刷屏",
                    }
                )
                continue
            q.append((t, canon))

        after_user_flood.append(item)

    # --- Step 3.2: Sliding-window group repeat folding ---
    enable_group_fold = rules_config.get("l3_group_fold", True)
    if not enable_group_fold:
        for it in after_user_flood:
            it["repeat_count"] = 1
            it["window_span_sec"] = 0.0
            it["is_clustered"] = False
        return after_user_flood, blocked, {
            "same_user_flood_blocked": same_user_blocked,
            "group_repeat_folded": 0,
            "emotion_cluster_dropped": 0,
        }

    group_window = float(rules_config.get("l3_group_window_sec", 15.0))
    group_sim_threshold = float(rules_config.get("l3_group_similarity", 0.82))
    drop_pure_emotion = bool(rules_config.get("l3_drop_pure_emotion_clusters", False))

    # Active clusters within the sliding window; finalized clusters move to output
    active_clusters: list[dict] = []
    # Exact canonical index for O(1) exact match within active window
    exact_map: dict[str, dict] = {}
    finalized: list[dict] = []

    def _evict_expired(current_time: float) -> None:
        nonlocal active_clusters
        remaining: list[dict] = []
        for c in active_clusters:
            if (current_time - c["_start_time"]) > group_window:
                finalized.append(c)
                if exact_map.get(c["canonical"]) is c:
                    exact_map.pop(c["canonical"], None)
            else:
                remaining.append(c)
        active_clusters = remaining

    for item in after_user_flood:
        t = float(item.get("time_sec", 0.0))
        canon = str(item.get("canonical", ""))
        _evict_expired(t)

        # 1. Exact canonical match first (very fast for large danmaku sets)
        matched = exact_map.get(canon)
        # 2. Fuzzy similarity check against recent clusters (bounded for performance)
        if matched is None and canon:
            for c in reversed(active_clusters[-40:]):
                if text_similarity(canon, c["canonical"]) >= group_sim_threshold:
                    matched = c
                    break

        if matched is not None:
            matched["repeat_count"] += 1
            matched["_last_time"] = max(matched["_last_time"], t)
            matched["window_span_sec"] = round(matched["_last_time"] - matched["_start_time"], 2)
            matched["is_clustered"] = True
            matched["emotion_multiplier"] = max(
                matched.get("emotion_multiplier", 1.0),
                item.get("emotion_multiplier", 1.0),
            )
            group_folded_count += 1
        else:
            cluster = {
                "time_sec": round(t, 2),
                "text": item["text"],
                "raw_text": item.get("raw_text", item["text"]),
                "canonical": canon,
                "mode": item.get("mode", 1),
                "color": item.get("color", "#FFFFFF"),
                "user_hash": item.get("user_hash", ""),
                "emotion_multiplier": item.get("emotion_multiplier", 1.0),
                "repeat_count": 1,
                "window_span_sec": 0.0,
                "is_clustered": False,
                "_start_time": t,
                "_last_time": t,
            }
            active_clusters.append(cluster)
            exact_map[canon] = cluster

    finalized.extend(active_clusters)
    finalized.sort(key=lambda x: x["time_sec"])

    output: list[dict] = []
    for c in finalized:
        c.pop("_start_time", None)
        c.pop("_last_time", None)
        if drop_pure_emotion and c["is_clustered"] and is_pure_emotion_text(c["canonical"]):
            emotion_cluster_dropped += 1
            blocked.append(
                {
                    "time_sec": c["time_sec"],
                    "text": f"{c['text']} (x{c['repeat_count']})",
                    "user_hash": c.get("user_hash", ""),
                    "category": "info_density_blocked",
                    "reason": "严格模式过滤纯情绪复读簇",
                }
            )
            continue
        output.append(c)

    return output, blocked, {
        "same_user_flood_blocked": same_user_blocked,
        "group_repeat_folded": group_folded_count,
        "emotion_cluster_dropped": emotion_cluster_dropped,
    }
