from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.config import get_settings
from app.db.database import get_session_factory, init_db
from app.db.seed import get_setting_group, seed_defaults
from app.services.task_queue import task_queue
from app.utils.crypto import get_crypto
from app.utils.files import cleanup_old_media_files


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.ensure_directories()
    # Ensure local encryption key exists on boot
    _ = get_crypto().fernet
    await init_db()

    factory = get_session_factory()
    async with factory() as session:
        await seed_defaults(session)
        sys_cfg = await get_setting_group(session, "system")
        max_conc = int(sys_cfg.get("max_concurrent_tasks", settings.max_concurrent_tasks))
        if sys_cfg.get("auto_clean_media"):
            cleanup_old_media_files(int(sys_cfg.get("data_retention_days", settings.data_retention_days)))

    await task_queue.start(max_concurrent=max_conc)
    try:
        yield
    finally:
        await task_queue.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} API",
        version=settings.app_version,
        lifespan=lifespan,
    )

    # Allow Vite dev server during local development
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    # Serve compiled frontend static bundle from the same single port when built
    dist_dir = settings.frontend_dist_dir
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        if dist_dir.exists():
            candidate = (dist_dir / full_path).resolve()
            if full_path and dist_dir.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            index_html = dist_dir / "index.html"
            if index_html.exists():
                return FileResponse(index_html)
        return {
            "app": settings.app_name,
            "status": "backend_running",
            "hint": "前端静态资源尚未构建，请运行 scripts/start.sh 或在 frontend 目录执行 npm run build。",
        }

    return app


app = create_app()
