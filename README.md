# DanmuLens（弹幕视界）

> **零繁琐配置 · 按需爬取（仅弹幕 / 仅视频 / 视弹同爬） · 四级弹幕去噪防刷屏 · 多厂商可配置 LLM 智能总结**

`DanmuLens` 是一款单容器 / 单端口开箱即用的个人及小团队视频与弹幕智能洞察 Web 应用。粘贴视频链接即可完成元数据预解析、按需音视频/弹幕采集、四级弹幕去噪与群体复读折叠、高能时刻 Z-score 检测、以及流式 AI 总结与多轮追问。

## 核心特性

1. **零配置开箱即用**：内置 SQLite（WAL 模式）与 `asyncio` 异步任务队列，无需安装 MySQL/Redis；前端静态资源与 FastAPI 后端同端口托管，所有参数均在 Web 界面可视化热配置。
2. **三种灵活采集模式**：
   - **仅爬取弹幕** (`danmaku_only`)：极速抓取 B站分段 Protobuf / XML、YouTube Live Chat Replay、AcFun 弹幕，几乎不占磁盘。
   - **仅爬取视频** (`video_only`)：通过 `yt-dlp + FFmpeg` 拉取视频/轻量化音轨与平台 CC/AI 字幕。
   - **视频 + 弹幕同爬** (`both`)：自动时间轴对齐、导出可挂载 VLC/IINA 的 `.ass` 弹幕字幕，支持本地带弹幕回放与双视角融合总结。
3. **四级弹幕去噪与防刷屏引擎**：
   - **L1 规范化**：NFKC 全角转半角、清除零宽控制符、压缩恶意拉长重复字符（保留情绪倍率）、可选繁简统一。
   - **L2 规则与词库**：内置广告/引流正则、打卡灌水模板、无效字符/纯数字、引战与剧透词库，支持自定义黑白名单与白名单保护。
   - **L3 防刷屏与复读折叠**：同发送者（`midHash`）10 秒刷屏拦截；15 秒滑动时间窗群体复读折叠并保留 `repeat_count` 热度权重（节省 80%~99% Token 的同时精准保留高能信号）。
   - **L4 信息密度筛选**：键盘乱码识别与信息密度评分；支持原始弹幕永久留存与毫秒级离线重洗。
4. **多厂商可配置 LLM 与 Map-Reduce 长视频摘要**：
   - 原生支持 OpenAI 兼容协议（DeepSeek、通义千问、Kimi、智谱 GLM、硅基流动、OpenRouter、Groq、LM Studio / vLLM）、Google Gemini、Anthropic Claude、本地 Ollama。
   - 自动估算输入 Token，超长视频自动启用时间分段并发 Map-Reduce；SSE 实时流式输出带可点击跳转时间戳 `[MM:SS]` 的 Markdown 报告，支持多轮追问。
5. **安全与隐私可控**：
   - API Key 与可选站点 Cookie 使用 `data/.secret.key`（`0600` 权限）经 Fernet 加密存储，接口强制脱敏。
   - 内置 SSRF 防护（拦截私网/回环/元数据 IP）与无 `shell=True` 的参数数组调用。

## 快速启动

### 方式一：Docker Compose 一键启动（推荐）

```bash
docker compose up -d --build
```

启动后直接访问：<http://localhost:8000>

所有运行数据均持久化在 `./data` 目录中，迁移或备份只需复制该目录。

### 方式二：本地源码一键启动

环境要求：Python 3.11+、Node.js 20+、`FFmpeg`（macOS 可执行 `brew install ffmpeg`）。

```bash
chmod +x scripts/start.sh scripts/dev.sh
# 生产单端口启动 (http://localhost:8000)
./scripts/start.sh

# 或开发者前后端热重载模式 (前端 http://localhost:5173，后端 http://127.0.0.1:8000)
./scripts/dev.sh
```

> 首次打开界面若尚未准备视频链接或 LLM Key，可直接点击工作台右上角的 **「体验离线演示任务」** 预览弹幕密度高能曲线、清洗漏斗、拦截样本白名单重洗和时间戳跳转报告。

## 目录结构

```text
danmulens/
├── frontend/          # React 19 + TypeScript + Vite + Tailwind CSS + Recharts
├── backend/           # Python FastAPI + SQLAlchemy 2.0 (SQLite WAL) + yt-dlp
│   ├── app/
│   │   ├── api/       # RESTful & SSE 端点 (/api/v1/*)
│   │   ├── db/        # ORM 模型与内置规则/模板种子
│   │   ├── services/  # crawlers / danmaku / media / llm / task_queue
│   │   └── utils/     # crypto / ssrf_guard / tokenizer / files
│   ├── resources/     # 内置默认广告正则、灌水词库、5 套 Prompt 模板
│   └── tests/         # Pytest 单元与接口集成测试
├── scripts/           # start.sh & dev.sh 一键脚本
├── Dockerfile         # 多阶段构建（前端 + Python + FFmpeg 单镜像）
└── docker-compose.yml
```

## 运行自动化测试

```bash
cd backend
.venv/bin/pytest -v
```

## 合规说明

本项目仅面向个人离线学习、无障碍辅助阅读与内容研究，不内置任何绕过付费墙或 DRM 加密的功能。请遵守目标视频平台的服务条款与创作者版权协议。
