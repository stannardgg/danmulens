from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import FilterPreset
from app.schemas import FilterPresetIn, FilterPreviewRequest
from app.services.danmaku.pipeline import run_danmaku_pipeline
from app.services.danmaku.rule_filter import load_builtin_rules

router = APIRouter(tags=["filters"])


def _serialize_preset(p: FilterPreset) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "is_builtin": p.is_builtin,
        "rules_json": p.rules_json or {},
        "updated_at": p.updated_at,
    }


@router.get("/filter-presets")
async def list_filter_presets(db: AsyncSession = Depends(get_db)) -> list[dict]:
    res = await db.execute(
        select(FilterPreset).order_by(FilterPreset.is_builtin.desc(), FilterPreset.id.asc())
    )
    return [_serialize_preset(p) for p in res.scalars().all()]


@router.get("/filter-presets/builtin-lexicon")
async def get_builtin_lexicon() -> dict:
    data = load_builtin_rules()
    return {
        "ad_patterns": data.get("builtin_ad_patterns", []),
        "low_value_templates": data.get("builtin_low_value_templates", []),
        "toxic_keywords": data.get("builtin_toxic_keywords", []),
        "spoiler_keywords": data.get("builtin_spoiler_keywords", []),
    }


@router.post("/filter-presets", status_code=201)
async def create_filter_preset(req: FilterPresetIn, db: AsyncSession = Depends(get_db)) -> dict:
    preset = FilterPreset(
        name=req.name.strip(),
        description=req.description.strip(),
        is_builtin=False,
        rules_json=req.rules_json,
    )
    db.add(preset)
    await db.commit()
    await db.refresh(preset)
    return _serialize_preset(preset)


@router.put("/filter-presets/{preset_id}")
async def update_filter_preset(preset_id: str, req: FilterPresetIn, db: AsyncSession = Depends(get_db)) -> dict:
    preset = await db.get(FilterPreset, preset_id)
    if not preset:
        raise HTTPException(status_code=404, detail="过滤预设不存在")
    preset.name = req.name.strip()
    preset.description = req.description.strip()
    preset.rules_json = req.rules_json
    await db.commit()
    await db.refresh(preset)
    return _serialize_preset(preset)


@router.delete("/filter-presets/{preset_id}")
async def delete_filter_preset(preset_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    preset = await db.get(FilterPreset, preset_id)
    if not preset:
        raise HTTPException(status_code=404, detail="过滤预设不存在")
    if preset.is_builtin:
        raise HTTPException(status_code=400, detail="系统内置预设不可删除，您可以直接微调规则或另存为自定义预设")
    await db.delete(preset)
    await db.commit()
    return {"ok": True}


@router.post("/filters/preview")
async def preview_filter_sandbox(req: FilterPreviewRequest, db: AsyncSession = Depends(get_db)) -> dict:
    """Interactive rule testing sandbox: paste sample lines and inspect exact L1-L4 hits."""
    rules_cfg: dict = {}
    if req.filter_preset_id:
        preset = await db.get(FilterPreset, req.filter_preset_id)
        if preset:
            rules_cfg = dict(preset.rules_json or {})
    if req.rules_json is not None:
        rules_cfg.update(req.rules_json)

    # Parse lines; optionally allow "time|user|text" or plain "text"
    raw_items: list[dict] = []
    for idx, line in enumerate(req.sample_lines):
        s = line.strip()
        if not s:
            continue
        time_sec = float(idx * 1.5)
        user_hash = f"sandbox_{idx}"
        text = s
        if "|" in s:
            parts = [p.strip() for p in s.split("|", 2)]
            if len(parts) == 3:
                try:
                    time_sec = float(parts[0])
                    user_hash = parts[1]
                    text = parts[2]
                except ValueError:
                    pass
        raw_items.append({"time_sec": time_sec, "text": text, "user_hash": user_hash, "mode": 1, "color": "#FFFFFF"})

    pipe_out = run_danmaku_pipeline(raw_items, rules_cfg, max_blocked_samples=1000)
    return {
        "stats": pipe_out.stats,
        "cleaned": pipe_out.cleaned,
        "blocked": pipe_out.blocked_samples,
    }
