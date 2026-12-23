#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> [DanmuLens Dev] 准备前后端热重载环境..."
cd "$ROOT_DIR/backend"
if command -v uv >/dev/null 2>&1; then
  uv venv --python 3.12 --allow-existing .venv || uv venv --allow-existing .venv
  uv pip install --python .venv/bin/python -e ".[dev]"
  PYTHON_BIN="$ROOT_DIR/backend/.venv/bin/python"
else
  python3 -m venv .venv
  .venv/bin/pip install -e ".[dev]"
  PYTHON_BIN="$ROOT_DIR/backend/.venv/bin/python"
fi

cd "$ROOT_DIR/frontend"
if [ ! -d node_modules ]; then
  npm install
fi

cleanup() {
  echo ""
  echo "==> 正在停止开发服务器..."
  kill 0 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "==> 启动后端 FastAPI (http://127.0.0.1:8000)..."
(cd "$ROOT_DIR/backend" && "$PYTHON_BIN" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload) &

echo "==> 启动前端 Vite Dev Server (http://localhost:5173)..."
(cd "$ROOT_DIR/frontend" && npm run dev) &

wait
