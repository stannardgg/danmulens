#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> [DanmuLens] 检查运行环境..."
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "警告：未检测到 ffmpeg。视频音画合并与音轨提取需要 FFmpeg（macOS: brew install ffmpeg）。"
fi

echo "==> [1/3] 初始化 Python 后端环境..."
cd "$ROOT_DIR/backend"
if command -v uv >/dev/null 2>&1; then
  uv venv --python 3.12 --allow-existing .venv || uv venv --allow-existing .venv
  uv pip install --python .venv/bin/python -e .
  PYTHON_BIN="$ROOT_DIR/backend/.venv/bin/python"
else
  python3 -m venv .venv
  .venv/bin/pip install -e .
  PYTHON_BIN="$ROOT_DIR/backend/.venv/bin/python"
fi

echo "==> [2/3] 构建前端静态资源..."
cd "$ROOT_DIR/frontend"
if [ ! -d node_modules ]; then
  npm install
fi
npm run build

echo "==> [3/3] 启动 DanmuLens 单端口服务 (http://localhost:8000)..."
cd "$ROOT_DIR/backend"
exec "$PYTHON_BIN" -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
