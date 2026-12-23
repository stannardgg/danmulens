from __future__ import annotations

import math
import re
from collections import Counter

_KEYBOARD_MASH_RE = re.compile(
    r"^(?:[asdfghjklzxcvbnmqwertyuiop]{6,}|(?:as|df|gh|jk|zx|cv|qw|er){3,})$",
    re.IGNORECASE,
)
_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_PUNCT_RE = re.compile(r"[\W_]", re.UNICODE)
_VOWEL_RE = re.compile(r"[aeiouAEIOU]")


def shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    total = len(text)
    return -sum((c / total) * math.log2(c / total) for c in counts.values())


def is_gibberish(text: str) -> bool:
    compact = re.sub(r"\s+", "", text)
    if len(compact) < 5:
        return False
    # Check pure ASCII keyboard mashing (long consonant runs or known keyboard rows)
    if compact.isascii() and compact.isalpha():
        if _KEYBOARD_MASH_RE.match(compact):
            vowels = len(_VOWEL_RE.findall(compact))
            if vowels / len(compact) < 0.2:
                return True
        # Extremely low entropy repeating nonsense e.g. abababababab
        if len(compact) >= 8 and shannon_entropy(compact.lower()) < 1.3:
            return True
    return False


def compute_info_density_score(text: str, repeat_count: int = 1) -> float:
    """
    Heuristic information density score in [0.0, 1.0]:
    Rewards meaningful length, character diversity (entropy), high content-char ratio,
    explanatory/analytical punctuation or question marks, and penalizes pure filler.
    """
    if not text:
        return 0.0
    n = len(text)
    cjk_len = len(_CJK_CHAR_RE.findall(text))
    punct_len = len(_PUNCT_RE.findall(text))
    content_ratio = max(0.0, (n - punct_len) / max(1, n))

    # Length contribution (saturates around 14 CJK chars or 28 ASCII chars)
    effective_len = cjk_len * 2 + (n - cjk_len - punct_len)
    len_score = min(1.0, effective_len / 24.0)

    # Character entropy contribution
    ent = shannon_entropy(text)
    ent_score = min(1.0, ent / 3.2)

    # Bonus for opinion/fact/question markers (因为/但是/其实/注意/勘误/价格/参数/为什么/?)
    insight_bonus = 0.0
    if re.search(r"(?:其实|但是|不过|注意|勘误|错了|不对|补充|建议|推荐|性价比|为什么|怎么|原理|版本|参数|对比|数据|源码|教程|课代表|[?？])", text):
        insight_bonus = 0.22

    # Mild bonus for high collective signal (unless filtered as pure emotion earlier)
    crowd_bonus = min(0.15, math.log1p(max(0, repeat_count - 1)) * 0.04)

    score = 0.38 * len_score + 0.30 * ent_score + 0.22 * content_ratio + insight_bonus + crowd_bonus
    return round(min(1.0, max(0.0, score)), 3)


def run_l4_semantic_filter(
    items: list[dict],
    rules_config: dict,
    *,
    whitelist_words: list[str] | None = None,
) -> tuple[list[dict], list[dict], int]:
    """L4 Information Density & Gibberish Filter."""
    block_gibberish = bool(rules_config.get("l4_block_gibberish", True))
    enable_density = bool(rules_config.get("l4_info_density_filter", False))
    min_score = float(rules_config.get("l4_min_info_score", 0.45))
    wl = [w.lower() for w in (whitelist_words or []) if w]

    kept: list[dict] = []
    blocked: list[dict] = []

    for item in items:
        text = str(item.get("text", ""))
        lower = text.lower()
        score = compute_info_density_score(text, int(item.get("repeat_count", 1)))
        item["info_score"] = score

        if any(w in lower for w in wl):
            kept.append(item)
            continue

        if block_gibberish and is_gibberish(text):
            blocked.append(
                {
                    "time_sec": item.get("time_sec", 0.0),
                    "text": text,
                    "user_hash": item.get("user_hash", ""),
                    "category": "info_density_blocked",
                    "reason": "检测到键盘乱码/无意义字符",
                }
            )
            continue

        if enable_density and score < min_score:
            blocked.append(
                {
                    "time_sec": item.get("time_sec", 0.0),
                    "text": text,
                    "user_hash": item.get("user_hash", ""),
                    "category": "info_density_blocked",
                    "reason": f"信息密度评分偏低 ({score:.2f} < {min_score:.2f})",
                }
            )
            continue

        kept.append(item)

    return kept, blocked, len(blocked)
