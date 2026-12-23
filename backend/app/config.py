from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Zero-config defaults; every field works out-of-the-box with no .env required."""

    model_config = SettingsConfigDict(
        env_prefix="DANMULENS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DanmuLens"
    app_version: str = "1.0.0"
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False

    # Unified local persistence root (single mounted directory ./data)
    data_dir: Path = Path(os.getenv("DANMULENS_DATA_DIR", str(PROJECT_ROOT / "data")))
    database_url: str | None = None

    # Concurrency & retention defaults (also overridable via env without prefix per docker-compose)
    max_concurrent_tasks: int = int(os.getenv("MAX_CONCURRENT_TASKS", "2"))
    data_retention_days: int = int(os.getenv("DATA_RETENTION_DAYS", "30"))
    storage_soft_limit_gb: float = float(os.getenv("STORAGE_SOFT_LIMIT_GB", "20.0"))

    # Frontend compiled dist directory served directly by FastAPI on the same port
    frontend_dist_dir: Path = Path(
        os.getenv("DANMULENS_FRONTEND_DIST", str(PROJECT_ROOT / "frontend" / "dist"))
    )

    # Resources directory (builtin rules, default prompts)
    resources_dir: Path = BACKEND_DIR / "resources"

    # Security toggle (can only be disabled explicitly in unit tests if mocking local HTTP)
    allow_private_network_in_tests: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def secret_key_path(self) -> Path:
        return self.data_dir / ".secret.key"

    @property
    def tasks_dir(self) -> Path:
        return self.data_dir / "tasks"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{self.db_path.as_posix()}"

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
