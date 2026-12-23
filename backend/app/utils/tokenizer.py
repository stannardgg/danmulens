from __future__ import annotations

import re

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f\uff00-\uffef]")
_WORD_RE = re.compile(r"[A-Za-z0-9_]+")


def estimate_tokens(text: str) -> int:
    """
    Fast dependency-free token estimator calibrated for mixed Chinese/English LLM inputs.
    - CJK characters typically average ~0.7-1.0 tokens depending on tokenizer (conservative 0.85)
    - Latin words average ~1.3 tokens
    - Remaining punctuation/whitespace ~0.25 tokens per char
    """
    if not text:
        return 0
    cjk_count = len(_CJK_RE.findall(text))
    words = _WORD_RE.findall(text)
    latin_tokens = sum(max(1, (len(w) + 3) // 4) for w in words)
    other_len = max(0, len(text) - cjk_count - sum(len(w) for w in words))
    return max(1, int(cjk_count * 0.9 + latin_tokens + other_len * 0.25))


def estimate_danmaku_tokens(items: list[dict]) -> int:
    """Estimate token count if danmaku items were serialized to LLM context."""
    total = 0
    for item in items:
        text = str(item.get("text", ""))
        # Add ~5 tokens overhead for timestamp/formatting per danmaku entry
        total += estimate_tokens(text) + 5
    return total
