from __future__ import annotations

import json
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import AppSetting, FilterPreset, PromptTemplate

DEFAULT_APP_SETTINGS: dict[str, dict] = {
    "system": {
        "max_concurrent_tasks": 2,
        "storage_soft_limit_gb": 20.0,
        "data_retention_days": 30,
        "auto_clean_media": False,
        "default_quality": "720p",
        "default_filter_preset_id": "preset_standard",
    },
    "asr": {
        "strategy": "subtitle_first",  # subtitle_first | cloud_whisper | local_whisper | multimodal_first
        "cloud_api_base": "https://api.openai.com/v1",
        "cloud_model": "whisper-1",
        "cloud_api_key_encrypted": "",
        "local_model_size": "small",
        "local_device": "auto",
        "enable_keyframes": False,
        "keyframe_scene_threshold": 0.35,
    },
    "credentials": {
        "bilibili_cookie_encrypted": "",
        "youtube_cookie_encrypted": "",
        "acfun_cookie_encrypted": "",
        "niconico_cookie_encrypted": "",
    },
}


async def seed_defaults(session: AsyncSession) -> None:
    """Idempotently seed builtin filter presets, prompt templates, and default settings."""
    settings = get_settings()

    # 1. Filter Presets
    rules_file = settings.resources_dir / "default_rules.json"
    if rules_file.exists():
        data = json.loads(rules_file.read_text(encoding="utf-8"))
        for item in data.get("presets", []):
            existing = await session.get(FilterPreset, item["id"])
            if existing is None:
                session.add(
                    FilterPreset(
                        id=item["id"],
                        name=item["name"],
                        description=item.get("description", ""),
                        is_builtin=True,
                        rules_json=item["rules_json"],
                    )
                )

    # 2. Prompt Templates
    prompts_file = settings.resources_dir / "default_prompts.json"
    if prompts_file.exists():
        prompts = json.loads(prompts_file.read_text(encoding="utf-8"))
        for tpl in prompts:
            existing = await session.get(PromptTemplate, tpl["id"])
            if existing is None:
                session.add(
                    PromptTemplate(
                        id=tpl["id"],
                        name=tpl["name"],
                        description=tpl.get("description", ""),
                        scope=tpl.get("scope", "all"),
                        system_prompt=tpl["system_prompt"],
                        user_prompt_template=tpl["user_prompt_template"],
                        is_builtin=True,
                    )
                )

    # 3. Default App Settings
    for key, val in DEFAULT_APP_SETTINGS.items():
        existing = await session.get(AppSetting, key)
        if existing is None:
            merged = dict(val)
            if key == "system":
                merged["max_concurrent_tasks"] = settings.max_concurrent_tasks
                merged["data_retention_days"] = settings.data_retention_days
                merged["storage_soft_limit_gb"] = settings.storage_soft_limit_gb
            session.add(AppSetting(key=key, value_json=merged))

    await session.commit()


async def get_setting_group(session: AsyncSession, key: str) -> dict:
    row = await session.get(AppSetting, key)
    base = dict(DEFAULT_APP_SETTINGS.get(key, {}))
    if row and isinstance(row.value_json, dict):
        base.update(row.value_json)
    return base


async def get_all_settings(session: AsyncSession) -> dict[str, dict]:
    result = await session.execute(select(AppSetting))
    rows = {r.key: r.value_json for r in result.scalars().all()}
    merged: dict[str, dict] = {}
    for key, default_val in DEFAULT_APP_SETTINGS.items():
        group = dict(default_val)
        if key in rows and isinstance(rows[key], dict):
            group.update(rows[key])
        merged[key] = group
    return merged
