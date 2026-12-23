from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import LlmProfile
from app.schemas import LlmProfileIn, LlmProfileTestRequest
from app.services.llm.providers import LLM_PROVIDER_CATALOG
from app.services.llm.router import LlmRuntimeConfig, test_llm_connection
from app.utils.crypto import get_crypto, mask_secret

router = APIRouter(prefix="/llm-profiles", tags=["llm-profiles"])


def _serialize_profile(p: LlmProfile) -> dict:
    raw_key = get_crypto().decrypt(p.api_key_encrypted)
    return {
        "id": p.id,
        "name": p.name,
        "provider": p.provider,
        "provider_preset": p.provider_preset,
        "base_url": p.base_url,
        "api_key_masked": mask_secret(raw_key) if raw_key else "",
        "has_api_key": bool(raw_key),
        "model_name": p.model_name,
        "context_window": p.context_window,
        "supports_multimodal": p.supports_multimodal,
        "default_params_json": p.default_params_json or {},
        "is_default": p.is_default,
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


@router.get("/providers")
async def get_provider_catalog() -> list[dict]:
    return LLM_PROVIDER_CATALOG


@router.get("")
async def list_profiles(db: AsyncSession = Depends(get_db)) -> list[dict]:
    res = await db.execute(
        select(LlmProfile).order_by(LlmProfile.is_default.desc(), LlmProfile.created_at.desc())
    )
    return [_serialize_profile(p) for p in res.scalars().all()]


@router.post("", status_code=201)
async def create_profile(req: LlmProfileIn, db: AsyncSession = Depends(get_db)) -> dict:
    # Auto-set as default if this is the first profile
    existing_count = len((await db.execute(select(LlmProfile.id))).scalars().all())
    should_be_default = req.is_default or existing_count == 0
    if should_be_default:
        await db.execute(update(LlmProfile).values(is_default=False))

    profile = LlmProfile(
        name=req.name.strip(),
        provider=req.provider,
        provider_preset=req.provider_preset,
        base_url=req.base_url.strip(),
        api_key_encrypted=get_crypto().encrypt(req.api_key.strip()) if req.api_key else "",
        model_name=req.model_name.strip(),
        context_window=req.context_window,
        supports_multimodal=req.supports_multimodal,
        default_params_json=req.default_params_json,
        is_default=should_be_default,
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return _serialize_profile(profile)


@router.put("/{profile_id}")
async def update_profile(profile_id: str, req: LlmProfileIn, db: AsyncSession = Depends(get_db)) -> dict:
    profile = await db.get(LlmProfile, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="LLM 配置档案不存在")

    if req.is_default:
        await db.execute(update(LlmProfile).where(LlmProfile.id != profile_id).values(is_default=False))

    profile.name = req.name.strip()
    profile.provider = req.provider
    profile.provider_preset = req.provider_preset
    profile.base_url = req.base_url.strip()
    # Keep existing encrypted API key when client submits None or empty string on edit unless explicitly changed
    if req.api_key is not None and req.api_key.strip() and "****" not in req.api_key:
        profile.api_key_encrypted = get_crypto().encrypt(req.api_key.strip())
    profile.model_name = req.model_name.strip()
    profile.context_window = req.context_window
    profile.supports_multimodal = req.supports_multimodal
    profile.default_params_json = req.default_params_json
    profile.is_default = req.is_default

    await db.commit()
    await db.refresh(profile)
    return _serialize_profile(profile)


@router.delete("/{profile_id}")
async def delete_profile(profile_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    profile = await db.get(LlmProfile, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="LLM 配置档案不存在")
    was_default = profile.is_default
    await db.delete(profile)
    await db.commit()

    if was_default:
        res = await db.execute(select(LlmProfile).order_by(LlmProfile.created_at.asc()).limit(1))
        next_p = res.scalar_one_or_none()
        if next_p:
            next_p.is_default = True
            await db.commit()

    return {"ok": True}


@router.post("/test")
async def test_profile(req: LlmProfileTestRequest, db: AsyncSession = Depends(get_db)) -> dict:
    provider = req.provider
    base_url = req.base_url.strip()
    api_key = req.api_key.strip()
    model_name = req.model_name.strip()
    proxy_url = req.proxy_url

    if req.profile_id:
        profile = await db.get(LlmProfile, req.profile_id)
        if not profile:
            raise HTTPException(status_code=404, detail="LLM 配置档案不存在")
        provider = profile.provider
        base_url = base_url or profile.base_url
        if not api_key or "****" in api_key:
            api_key = get_crypto().decrypt(profile.api_key_encrypted)
        model_name = model_name or profile.model_name
        proxy_url = proxy_url or (profile.default_params_json or {}).get("proxy_url")

    if not model_name:
        raise HTTPException(status_code=400, detail="请填写模型名称 (model_name)")

    cfg = LlmRuntimeConfig(
        provider=provider,
        base_url=base_url,
        api_key=api_key,
        model_name=model_name,
        proxy_url=proxy_url or None,
    )
    return await test_llm_connection(cfg)
