from __future__ import annotations

from fastapi import APIRouter

from app.api import danmaku, filters, llm_profiles, probe, prompts, settings, summaries, tasks

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(probe.router)
api_router.include_router(tasks.router)
api_router.include_router(danmaku.router)
api_router.include_router(summaries.router)
api_router.include_router(llm_profiles.router)
api_router.include_router(prompts.router)
api_router.include_router(filters.router)
api_router.include_router(settings.router)
