from __future__ import annotations

from dataclasses import dataclass

from app.services.danmaku.flood_dedup import run_l3_anti_flood_and_fold
from app.services.danmaku.normalizer import normalize_danmaku_text
from app.services.danmaku.rule_filter import RuleFilter
from app.services.danmaku.semantic_filter import run_l4_semantic_filter
from app.utils.tokenizer import estimate_danmaku_tokens


@dataclass
class FilterPipelineOutput:
    cleaned: list[dict]
    blocked_samples: list[dict]
    stats: dict
    raw_count: int
    cleaned_count: int
    folded_count: int


def run_danmaku_pipeline(
    raw_items: list[dict],
    rules_config: dict,
    *,
    max_blocked_samples: int = 500,
) -> FilterPipelineOutput:
    """
    Execute the complete 4-stage Danmaku filtering pipeline:
      L1 Normalization -> L2 Rule & Lexicon Filter -> L3 Anti-Flood & Repeat Fold -> L4 Info Density
    Preserves raw data untouched and produces detailed breakdown metrics + blocked sample log.
    """
    cfg = rules_config or {}
    raw_count = len(raw_items)
    if raw_count == 0:
        return FilterPipelineOutput(
            cleaned=[],
            blocked_samples=[],
            stats={
                "raw_count": 0,
                "cleaned_count": 0,
                "reduction_ratio": 0.0,
                "breakdown": {
                    "spam_ad_blocked": 0,
                    "low_value_template_blocked": 0,
                    "invalid_char_blocked": 0,
                    "toxic_or_spoiler_blocked": 0,
                    "custom_rule_blocked": 0,
                    "same_user_flood_blocked": 0,
                    "group_repeat_folded": 0,
                    "info_density_blocked": 0,
                },
                "estimated_token_saved": 0,
                "raw_estimated_tokens": 0,
                "cleaned_estimated_tokens": 0,
            },
            raw_count=0,
            cleaned_count=0,
            folded_count=0,
        )

    l1_enabled = bool(cfg.get("l1_normalize", True))
    compress_elongated = bool(cfg.get("l1_compress_elongated", True))
    trad_to_simp = bool(cfg.get("l1_trad_to_simp", False))

    rule_filter = RuleFilter(cfg)
    breakdown = {
        "spam_ad_blocked": 0,
        "low_value_template_blocked": 0,
        "invalid_char_blocked": 0,
        "toxic_or_spoiler_blocked": 0,
        "custom_rule_blocked": 0,
        "same_user_flood_blocked": 0,
        "group_repeat_folded": 0,
        "info_density_blocked": 0,
    }
    blocked_all: list[dict] = []
    after_l2: list[dict] = []

    for raw in raw_items:
        raw_text = str(raw.get("text", ""))
        time_sec = float(raw.get("time_sec", 0.0))
        user_hash = str(raw.get("user_hash", "") or "")

        if l1_enabled:
            norm = normalize_danmaku_text(
                raw_text,
                compress_elongated=compress_elongated,
                trad_to_simp=trad_to_simp,
            )
            text = norm.text
            canonical = norm.canonical
            emo_mult = norm.emotion_multiplier
        else:
            text = raw_text.strip()
            canonical = text.lower()
            emo_mult = 1.0

        passed, category, detail = rule_filter.check(text, canonical)
        if not passed:
            if category in breakdown:
                breakdown[category] += 1
            blocked_all.append(
                {
                    "time_sec": round(time_sec, 2),
                    "text": raw_text,
                    "user_hash": user_hash,
                    "category": category or "invalid_char_blocked",
                    "reason": detail or "规则拦截",
                }
            )
            continue

        after_l2.append(
            {
                "time_sec": round(time_sec, 2),
                "text": text,
                "raw_text": raw_text,
                "canonical": canonical,
                "mode": int(raw.get("mode", 1) or 1),
                "color": str(raw.get("color", "#FFFFFF") or "#FFFFFF"),
                "user_hash": user_hash,
                "emotion_multiplier": emo_mult,
            }
        )

    # L3 Anti-flood & Group Repeat Folding
    after_l3, l3_blocked, l3_counts = run_l3_anti_flood_and_fold(after_l2, cfg)
    breakdown["same_user_flood_blocked"] = l3_counts["same_user_flood_blocked"]
    breakdown["group_repeat_folded"] = l3_counts["group_repeat_folded"]
    breakdown["info_density_blocked"] += l3_counts["emotion_cluster_dropped"]
    blocked_all.extend(l3_blocked)

    # L4 Semantic / Information Density Filter
    cleaned, l4_blocked, l4_count = run_l4_semantic_filter(
        after_l3,
        cfg,
        whitelist_words=cfg.get("custom_whitelist_words", []),
    )
    breakdown["info_density_blocked"] += l4_count
    blocked_all.extend(l4_blocked)

    # Clean internal keys from final output
    final_cleaned: list[dict] = []
    for item in cleaned:
        final_cleaned.append(
            {
                "time_sec": item["time_sec"],
                "text": item["text"],
                "mode": item.get("mode", 1),
                "color": item.get("color", "#FFFFFF"),
                "user_hash": item.get("user_hash", ""),
                "repeat_count": int(item.get("repeat_count", 1)),
                "window_span_sec": float(item.get("window_span_sec", 0.0)),
                "is_clustered": bool(item.get("is_clustered", False)),
                "emotion_multiplier": float(item.get("emotion_multiplier", 1.0)),
                "info_score": float(item.get("info_score", 0.5)),
            }
        )

    cleaned_count = len(final_cleaned)
    reduction_ratio = round(max(0.0, 1.0 - (cleaned_count / raw_count)), 4)

    raw_tokens = estimate_danmaku_tokens(raw_items)
    cleaned_tokens = estimate_danmaku_tokens(final_cleaned)
    token_saved = max(0, raw_tokens - cleaned_tokens)

    stats = {
        "raw_count": raw_count,
        "cleaned_count": cleaned_count,
        "reduction_ratio": reduction_ratio,
        "breakdown": breakdown,
        "estimated_token_saved": token_saved,
        "raw_estimated_tokens": raw_tokens,
        "cleaned_estimated_tokens": cleaned_tokens,
    }

    return FilterPipelineOutput(
        cleaned=final_cleaned,
        blocked_samples=blocked_all[:max_blocked_samples],
        stats=stats,
        raw_count=raw_count,
        cleaned_count=cleaned_count,
        folded_count=breakdown["group_repeat_folded"],
    )
