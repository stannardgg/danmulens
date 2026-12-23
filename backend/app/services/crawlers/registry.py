from __future__ import annotations

from app.services.crawlers.acfun import AcFunAdapter
from app.services.crawlers.base import BasePlatformAdapter
from app.services.crawlers.bilibili import BilibiliAdapter
from app.services.crawlers.generic import GenericYtdlpAdapter, NiconicoAdapter
from app.utils.ssrf_guard import validate_external_url
from app.services.crawlers.youtube import YouTubeAdapter

_ADAPTERS: list[BasePlatformAdapter] = [
    BilibiliAdapter(),
    YouTubeAdapter(),
    AcFunAdapter(),
    NiconicoAdapter(),
    GenericYtdlpAdapter(),
]


def resolve_adapter(url: str) -> BasePlatformAdapter:
    """Validate URL for SSRF (except bare BV IDs) and match the right platform adapter."""
    raw = (url or "").strip()
    if raw.startswith("BV") and len(raw) == 12:
        raw = f"https://www.bilibili.com/video/{raw}"
    validate_external_url(raw)
    for adapter in _ADAPTERS:
        if adapter.can_handle(raw):
            return adapter
    return _ADAPTERS[-1]
