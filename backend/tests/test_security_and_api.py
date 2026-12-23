from __future__ import annotations

import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app.utils.crypto import CryptoManager, mask_secret
from app.utils.files import sanitize_filename
from app.utils.ssrf_guard import SSRFError, validate_external_url


def test_crypto_and_masking(tmp_path: Path):
    key_path = tmp_path / ".secret.key"
    cm = CryptoManager(key_path=key_path)
    secret = "sk-proj-supersecretkey12349a2f"
    enc = cm.encrypt(secret)
    assert enc != secret
    assert cm.decrypt(enc) == secret
    assert key_path.exists()
    # Verify 0600 permissions on Unix
    mode = os.stat(key_path).st_mode & 0o777
    assert mode == 0o600
    assert mask_secret(secret) == "sk-****9a2f"


def test_ssrf_guard_and_filename_sanitization():
    for bad in (
        "http://127.0.0.1:8000/admin",
        "http://localhost/internal",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/secret",
        "http://192.168.1.1/router",
        "file:///etc/passwd",
        "ftp://example.com/a.mp4",
    ):
        with pytest.raises(SSRFError):
            validate_external_url(bad, resolve_dns=False)

    assert validate_external_url("https://www.bilibili.com/video/BV1xx411c7mD", resolve_dns=False).startswith("https://")
    assert ".." not in sanitize_filename("../../etc/passwd")
    assert "/" not in sanitize_filename("foo/bar\\baz.mp4")


@pytest.fixture
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DANMULENS_DATA_DIR", str(tmp_path / "data"))
    from app.config import get_settings
    from app.db.database import reset_engine
    import asyncio

    get_settings.cache_clear()
    asyncio.run(reset_engine())

    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        yield client

    get_settings.cache_clear()
    asyncio.run(reset_engine())


def test_end_to_end_api_lifecycle(api_client: TestClient):
    # 1. Health check
    r = api_client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    # 2. SSRF rejection on /probe and /tasks
    bad_probe = api_client.post("/api/v1/probe", json={"url": "http://169.254.169.254/latest/meta-data"})
    assert bad_probe.status_code == 400

    bad_task = api_client.post("/api/v1/tasks", json={"url": "http://127.0.0.1:8000/secret", "crawl_mode": "danmaku_only"})
    assert bad_task.status_code == 400

    # 3. Builtin presets & live sandbox preview
    presets = api_client.get("/api/v1/filter-presets").json()
    assert len(presets) >= 3
    preview = api_client.post(
        "/api/v1/filters/preview",
        json={
            "filter_preset_id": "preset_standard",
            "sample_lines": [
                "1|u1|第一",
                "2|u2|加v信 abc99881 领资料",
                "10|u3|前方高能",
                "12|u4|前方高能",
                "15|u5|注意看右上角室温变了",
            ],
        },
    )
    assert preview.status_code == 200
    pdata = preview.json()
    assert pdata["stats"]["raw_count"] == 5
    assert pdata["stats"]["cleaned_count"] == 2
    assert pdata["stats"]["breakdown"]["group_repeat_folded"] == 1

    # 4. LLM Profile CRUD & strict API key masking
    created_llm = api_client.post(
        "/api/v1/llm-profiles",
        json={
            "name": "测试 DeepSeek",
            "provider": "openai_compat",
            "provider_preset": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-testsecretkey99887766",
            "model_name": "deepseek-chat",
            "context_window": 64000,
            "supports_multimodal": False,
            "is_default": True,
        },
    )
    assert created_llm.status_code == 201
    llm_body = created_llm.json()
    assert "99887766" not in llm_body["api_key_masked"]
    assert llm_body["api_key_masked"].startswith("sk-****")
    assert llm_body["has_api_key"] is True

    # 5. Demo task lifecycle: query danmaku, offline refilter, estimate tokens, export formats, cleanup
    demo = api_client.post("/api/v1/tasks/demo")
    assert demo.status_code == 201
    task_id = demo.json()["id"]
    assert demo.json()["latest_danmaku_run"]["raw_count"] > 100
    assert demo.json()["latest_danmaku_run"]["cleaned_count"] < demo.json()["latest_danmaku_run"]["raw_count"]

    dm_resp = api_client.get(f"/api/v1/tasks/{task_id}/danmaku?view=cleaned")
    assert dm_resp.status_code == 200
    assert len(dm_resp.json()["density_buckets"]) > 0
    assert len(dm_resp.json()["highlights"]) >= 1

    refilter = api_client.post(
        f"/api/v1/tasks/{task_id}/danmaku/refilter",
        json={"filter_preset_id": "preset_strict", "add_whitelist_words": ["前排打卡"]},
    )
    assert refilter.status_code == 200
    assert refilter.json()["preset_id"] == "preset_strict"

    est = api_client.post(
        f"/api/v1/tasks/{task_id}/summaries/estimate",
        json={"scope": "combined", "prompt_template_id": "tpl_general"},
    )
    assert est.status_code == 200
    assert est.json()["estimated_prompt_tokens"] > 50

    for fmt in ("md", "json", "csv", "ass"):
        exp = api_client.get(f"/api/v1/tasks/{task_id}/export?format={fmt}")
        assert exp.status_code == 200
        assert len(exp.content) > 20

    # Keep summary cleanup + final delete
    clean_media = api_client.delete(f"/api/v1/tasks/{task_id}?keep_summary=true")
    assert clean_media.status_code == 200
    assert clean_media.json()["mode"] == "media_cleaned"

    full_del = api_client.delete(f"/api/v1/tasks/{task_id}")
    assert full_del.status_code == 200
    assert api_client.get(f"/api/v1/tasks/{task_id}").status_code == 404
