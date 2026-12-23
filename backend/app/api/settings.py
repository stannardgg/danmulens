from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db
from app.db.models import AppSetting
from app.db.seed import get_all_settings, get_setting_group
from app.schemas import SettingsUpdateRequest
from app.services.crawlers.base import DEFAULT_USER_AGENT
from app.services.media.ffmpeg_utils import is_ffmpeg_available
from app.services.task_queue import task_queue
from app.utils.crypto import get_crypto, mask_secret
from app.utils.files import cleanup_old_media_files, get_disk_usage_summary

router = APIRouter(tags=["settings"])


def _mask_settings_output(all_settings: dict[str, dict]) -> dict:
    crypto = get_crypto()
    asr = dict(all_settings.get("asr", {}))
    raw_asr_key = crypto.decrypt(asr.pop("cloud_api_key_encrypted", ""))
    asr["cloud_api_key_masked"] = mask_secret(raw_asr_key) if raw_asr_key else ""
    asr["has_cloud_api_key"] = bool(raw_asr_key)

    creds = dict(all_settings.get("credentials", {}))
    masked_creds: dict = {}
    for platform in ("bilibili", "youtube", "acfun", "niconico"):
        raw_c = crypto.decrypt(creds.get(f"{platform}_cookie_encrypted", ""))
        masked_creds[f"{platform}_has_cookie"] = bool(raw_c)
        masked_creds[f"{platform}_cookie_masked"] = mask_secret(raw_c) if raw_c else ""

    return {
        "system": all_settings.get("system", {}),
        "asr": asr,
        "credentials": masked_creds,
        "disk": get_disk_usage_summary(),
        "capabilities": {
            "ffmpeg_available": is_ffmpeg_available(),
        },
    }


@router.get("/health")
async def health_check() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "ffmpeg_available": is_ffmpeg_available(),
        "disk": get_disk_usage_summary(),
    }


@router.get("/settings")
async def get_settings_api(db: AsyncSession = Depends(get_db)) -> dict:
    all_settings = await get_all_settings(db)
    return _mask_settings_output(all_settings)


@router.put("/settings")
async def update_settings_api(req: SettingsUpdateRequest, db: AsyncSession = Depends(get_db)) -> dict:
    crypto = get_crypto()

    if req.system is not None:
        cur = await get_setting_group(db, "system")
        cur.update(req.system)
        row = await db.get(AppSetting, "system")
        if row:
            row.value_json = cur
        else:
            db.add(AppSetting(key="system", value_json=cur))
        # Hot-reload worker concurrency without restart!
        if "max_concurrent_tasks" in cur:
            try:
                task_queue.update_concurrency(int(cur["max_concurrent_tasks"]))
            except (TypeError, ValueError):
                pass

    if req.asr is not None:
        cur = await get_setting_group(db, "asr")
        patch = dict(req.asr)
        new_key = patch.pop("cloud_api_key", None)
        patch.pop("cloud_api_key_masked", None)
        patch.pop("has_cloud_api_key", None)
        cur.update(patch)
        if new_key is not None:
            if new_key == "":
                cur["cloud_api_key_encrypted"] = ""
            elif "****" not in new_key:
                cur["cloud_api_key_encrypted"] = crypto.encrypt(new_key.strip())
        row = await db.get(AppSetting, "asr")
        if row:
            row.value_json = cur
        else:
            db.add(AppSetting(key="asr", value_json=cur))

    if req.credentials is not None:
        cur = await get_setting_group(db, "credentials")
        for platform in ("bilibili", "youtube", "acfun", "niconico"):
            field = f"{platform}_cookie"
            if field in req.credentials:
                val = req.credentials[field]
                if val == "":
                    cur[f"{platform}_cookie_encrypted"] = ""
                elif isinstance(val, str) and "****" not in val:
                    cur[f"{platform}_cookie_encrypted"] = crypto.encrypt(val.strip())
        row = await db.get(AppSetting, "credentials")
        if row:
            row.value_json = cur
        else:
            db.add(AppSetting(key="credentials", value_json=cur))

    await db.commit()
    return _mask_settings_output(await get_all_settings(db))


@router.post("/settings/cleanup")
async def run_storage_cleanup(db: AsyncSession = Depends(get_db)) -> dict:
    sys_cfg = await get_setting_group(db, "system")
    days = int(sys_cfg.get("data_retention_days", 30))
    res = cleanup_old_media_files(days)
    return {**res, "disk": get_disk_usage_summary()}


@router.post("/settings/verify-bilibili-cookie")
async def verify_bilibili_cookie(db: AsyncSession = Depends(get_db)) -> dict:
    """Validate stored Bilibili cookie without exposing plaintext."""
    creds = await get_setting_group(db, "credentials")
    cookie = get_crypto().decrypt(creds.get("bilibili_cookie_encrypted", ""))
    if not cookie:
        return {"valid": False, "message": "未配置 B站 Cookie"}
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": DEFAULT_USER_AGENT, "Cookie": cookie, "Referer": "https://www.bilibili.com/"},
            timeout=10.0,
        ) as client:
            resp = await client.get("https://api.bilibili.com/x/web-interface/nav")
            data = resp.json().get("data", {})
            if data.get("isLogin"):
                return {
                    "valid": True,
                    "username": data.get("uname", ""),
                    "vip_status": bool(data.get("vipStatus")),
                    "message": f"凭证有效：已登录为 {data.get('uname', 'B站用户')}",
                }
            return {"valid": False, "message": "Cookie 已过期或无效，请重新粘贴。"}
    except Exception as exc:
        return {"valid": False, "message": f"校验请求失败：{exc}"}
