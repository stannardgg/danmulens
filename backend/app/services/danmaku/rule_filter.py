from __future__ import annotations

import json
import re
from functools import lru_cache

from app.config import get_settings


@lru_cache(maxsize=1)
def load_builtin_rules() -> dict:
    rules_path = get_settings().resources_dir / "default_rules.json"
    if not rules_path.exists():
        return {
            "builtin_ad_patterns": [],
            "builtin_low_value_templates": [],
            "builtin_toxic_keywords": [],
            "builtin_spoiler_keywords": [],
        }
    return json.loads(rules_path.read_text(encoding="utf-8"))


_PURE_NUMERIC_RE = re.compile(r"^[\d\s.,+\-*/]+$")
_NUMERIC_EMOTION_RE = re.compile(r"^(?:6{3,}|23{2,}|1{3,}|5{3,}|7{3,}|8{3,}|9{3,})$")
_PURE_PUNCT_RE = re.compile(r"^[\W_]+$", re.UNICODE)


class RuleFilter:
    """L2 Deterministic Rule & Lexicon Filter."""

    def __init__(self, rules_config: dict) -> None:
        self.cfg = rules_config or {}
        builtin = load_builtin_rules()

        self.ad_regexes = [
            re.compile(p) for p in builtin.get("builtin_ad_patterns", [])
        ]
        self.low_value_set = {
            t.lower() for t in builtin.get("builtin_low_value_templates", [])
        }
        self.toxic_words = [
            w.lower() for w in builtin.get("builtin_toxic_keywords", [])
        ]
        self.spoiler_words = [
            w.lower() for w in builtin.get("builtin_spoiler_keywords", [])
        ]

        self.custom_blacklist_regexes: list[re.Pattern[str]] = []
        for pattern in self.cfg.get("custom_blacklist_regex", []) or []:
            pattern_str = str(pattern).strip()
            if not pattern_str:
                continue
            try:
                self.custom_blacklist_regexes.append(re.compile(pattern_str, re.IGNORECASE))
            except re.error:
                continue

        self.custom_blacklist_words = [
            str(w).strip().lower()
            for w in (self.cfg.get("custom_blacklist_words", []) or [])
            if str(w).strip()
        ]
        self.custom_whitelist_words = [
            str(w).strip().lower()
            for w in (self.cfg.get("custom_whitelist_words", []) or [])
            if str(w).strip()
        ]

    def is_whitelisted(self, text: str) -> bool:
        lower = text.lower()
        return any(w in lower for w in self.custom_whitelist_words)

    def check(self, text: str, canonical: str) -> tuple[bool, str | None, str | None]:
        """
        Return (passed, category, detail).
        Categories:
          - spam_ad_blocked
          - low_value_template_blocked
          - invalid_char_blocked
          - toxic_or_spoiler_blocked
          - custom_rule_blocked
        """
        if not text:
            return False, "invalid_char_blocked", "空内容"

        # Whitelist bypasses L2 filtering
        if self.is_whitelisted(text):
            return True, None, None

        lower = text.lower()

        # 1. Custom blacklist words & regex
        for word in self.custom_blacklist_words:
            if word in lower:
                return False, "custom_rule_blocked", f"命中自定义屏蔽词: {word}"
        for rx in self.custom_blacklist_regexes:
            if rx.search(text):
                return False, "custom_rule_blocked", f"命中自定义正则: {rx.pattern}"

        # 2. Ads & promo links
        if self.cfg.get("l2_block_ads", True):
            for rx in self.ad_regexes:
                if rx.search(text):
                    return False, "spam_ad_blocked", "命中广告/引流特征"

        # 3. Toxic & spoiler filtering
        if self.cfg.get("l2_block_toxic", True):
            for word in self.toxic_words:
                if word in lower:
                    return False, "toxic_or_spoiler_blocked", "命中辱骂/引战词库"

        if self.cfg.get("l2_block_spoilers", False):
            for word in self.spoiler_words:
                if word in lower:
                    return False, "toxic_or_spoiler_blocked", "命中剧透拦截词库"

        # 4. Invalid characters / pure punctuation / pure digits / too short
        if self.cfg.get("l2_block_invalid_chars", True):
            if _PURE_PUNCT_RE.match(text):
                return False, "invalid_char_blocked", "纯标点或无效符号"
            if _PURE_NUMERIC_RE.match(text):
                keep_emotion = self.cfg.get("l2_keep_numeric_emotion", False)
                if not (keep_emotion and _NUMERIC_EMOTION_RE.match(canonical)):
                    return False, "invalid_char_blocked", "纯数字无实义弹幕"
            min_len = int(self.cfg.get("l2_min_length", 2))
            if len(canonical) < min_len:
                return False, "invalid_char_blocked", f"有效长度不足 ({len(canonical)} < {min_len})"

        # 5. Low-value check-in / filler templates
        if self.cfg.get("l2_block_low_value", True):
            if canonical in self.low_value_set:
                return False, "low_value_template_blocked", f"命中低质打卡/灌水模板: {text}"
            # Also match common suffixes like "打卡第3天", "前排围观"
            if re.match(r"^(?:前排|第一|沙发|打卡|签到|报到|火钳刘明|已三连|一键三连|下次一定)", canonical) and len(canonical) <= 6:
                return False, "low_value_template_blocked", f"命中打卡/套话前缀: {text}"

        return True, None, None
