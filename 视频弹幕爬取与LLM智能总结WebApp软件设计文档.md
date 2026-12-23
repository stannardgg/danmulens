# 视频弹幕爬取与 LLM 智能总结 Web App 软件设计文档

> **项目暂定名**：`DanmuLens`（弹幕视界 / 视频与弹幕智能洞察平台）  
> **文档版本**：v1.0（初始软件需求与架构设计文档）  
> **核心特性**：零繁琐配置 · 按需爬取（仅弹幕 / 仅视频 / 视弹同爬） · 多级弹幕去噪防刷屏 · 多厂商可配置 LLM 总结  
> **目标形态**：单容器 / 单端口开箱即用的个人及小团队 Web 应用

---

## 一、项目背景与设计原则

### 1.1 业务痛点与项目目标
在日常学习、内容调研、自媒体复盘与舆情分析中，用户经常面临以下痛点：
1. **工具割裂、配置繁琐**：传统视频下载工具与弹幕抓取脚本各自为政，依赖命令行参数、复杂的环境变量和外部数据库，上手门槛高。
2. **弹幕信噪比极低**：热门视频动辄数万条弹幕，充斥着刷屏复读、广告引流、无意义打卡（如“第一”“前排”“666”）和情绪宣泄，直接阅读或投喂大模型既浪费 Token 又严重稀释关键信息。
3. **长视频消费耗时**：面对 30 分钟至数小时的教程、访谈、评测或直播回放，用户往往希望快速获取**视频核心脉络**、**观众真实口碑/高能时刻**以及**二者交叉对照的深度洞察**。

本项目旨在打造一款**开箱即用、交互极简、扩展性强**的 Web App，实现“**粘贴链接 → 选模式一键爬取 → 自动清洗弹幕 → 可配 LLM 深度总结**”的端到端闭环。

### 1.2 核心设计原则

| 设计原则 | 具体落地要求 |
| :--- | :--- |
| **开箱即用（Zero-Config）** | 默认内置 SQLite 与本地异步任务队列，无需额外安装 MySQL/Redis；Docker 一条命令启动，前端页面与后端 API 同端口托管，所有配置均可在 Web 界面可视化完成。 |
| **按需采集（Flexible Modes）** | 每次任务可自由选择 **仅爬取弹幕**、**仅爬取视频** 或 **视频与弹幕同时爬取**；支持仅提取音轨/字幕以节省磁盘与带宽。 |
| **高信噪比清洗（Smart Filtering）** | 弹幕清洗兼顾“去垃圾”与“保热度”：广告与无意义灌水直接剔除，群体复读与玩梗刷屏按时间窗折叠并保留计数权重，原始数据完整留存且支持调整规则后一键重洗。 |
| **模型无关与可配置（BYO-LLM）** | 兼容 OpenAI 协议生态（DeepSeek、通义千问、Kimi、硅基流动等）、Google Gemini、Anthropic Claude 及本地 Ollama/vLLM；支持多模型档案切换、自定义 Prompt 与连通性一键测试。 |
| **渐进增强与隐私可控** | 公开视频无需配置 Cookie 即可抓取；API Key 与可选 Cookie 均本地加密存储；不依赖第三方云端账号体系，数据完全留存在用户本地。 |

---

## 二、系统整体架构设计

### 2.1 系统架构全景图

```mermaid
flowchart TB
    subgraph Client["前端交互层 (React + TypeScript + Tailwind)"]
        UI_HOME["快速采集工作台"]
        UI_DETAIL["任务监控与分析结果页 (SSE 实时流)"]
        UI_FILTER["弹幕清洗规则与报告工作台"]
        UI_CONFIG["LLM 与系统可视化设置中心"]
    end

    subgraph Backend["应用服务层 (Python FastAPI · 单端口统一托管)"]
        API["RESTful API & SSE 推送网关"]
        SCHED["内置轻量异步任务队列 (asyncio Worker)"]

        subgraph Crawler["多站点采集引擎"]
            RESOLVER["URL 识别与元数据预解析"]
            VIDEO_DL["视频/音频/字幕引擎 (yt-dlp + FFmpeg)"]
            DANMU_DL["弹幕抓取适配器 (B站 / YouTube / AcFun / Niconico)"]
        end

        subgraph Processor["内容处理与清洗引擎"]
            SPAM_PIPE["弹幕四级过滤与复读折叠引擎"]
            ASR["智能字幕降级与 ASR 转写模块"]
            ALIGN["视弹时间轴对齐与高能时刻检测"]
        end

        subgraph LLMEngine["可配置 LLM 总结引擎"]
            ROUTER["统一模型适配层 (OpenAI协议 / Gemini / Claude / Ollama)"]
            PROMPT["场景 Prompt 模板与上下文分片调度"]
            CRYPTO["凭证加密管理 (AES/Fernet)"]
        end
    end

    subgraph Storage["本地持久化层 (零外部依赖 · 单目录挂载)"]
        SQLITE[("SQLite 数据库 (WAL 模式)")]
        FS["本地媒体与数据目录 (视频/音轨/原始弹幕/清洗结果/报告)"]
    end

    Client <-->|"HTTP / SSE"| API
    API --> SCHED
    API --> RESOLVER
    API --> CRYPTO
    SCHED --> VIDEO_DL
    SCHED --> DANMU_DL
    DANMU_DL --> SPAM_PIPE
    VIDEO_DL --> ASR
    SPAM_PIPE --> ALIGN
    ASR --> ALIGN
    ALIGN --> PROMPT
    PROMPT --> ROUTER
    API <--> SQLITE
    Crawler --> FS
    Processor --> FS
    LLMEngine --> SQLITE
```

### 2.2 端到端核心业务时序图

```mermaid
sequenceDiagram
    actor User as 用户
    participant Web as Web 前端
    participant API as FastAPI 后端
    participant Crawl as 采集引擎
    participant Filter as 弹幕过滤引擎
    participant LLM as LLM 总结引擎

    User->>Web: 粘贴视频链接
    Web->>API: POST /api/parse (预解析 URL)
    API-->>Web: 返回标题、封面、时长、清晰度、弹幕预估量
    User->>Web: 选择模式 (仅弹幕/仅视频/同时)、过滤档位、是否自动总结
    Web->>API: POST /api/tasks (提交采集任务)
    API-->>Web: 返回 task_id，建立 SSE 进度订阅

    par 并行采集 (按所选模式触发)
        API->>Crawl: 抓取视频/音轨/平台字幕
        Crawl-->>API: 实时回传下载进度并落盘
    and
        API->>Crawl: 抓取全量原始弹幕 (Protobuf/XML/Chat)
        Crawl-->>API: 落盘 raw_danmaku.json
    end

    API->>Filter: 执行四级垃圾过滤与时间窗折叠
    Filter-->>API: 产出 clean_danmaku.json 与过滤统计报告
    API-->>Web: SSE 推送“采集与清洗完成”

    opt 用户开启自动总结或手动点击“生成总结”
        API->>LLM: 加载用户选定的 LLM 配置与 Prompt 模板
        Note over API,LLM: 自动完成字幕/ASR 提取与弹幕时间轴对齐
        LLM-->>API: 流式返回总结内容 (Tokens)
        API-->>Web: SSE 实时渲染 Markdown 报告与高能时间戳
    end
```

### 2.3 推荐技术栈选型

为严格落实“**无需繁琐配置、部署简单、二次开发友好**”，系统采用前后端一体化单仓库架构，生产构建时前端编译为静态文件直接由 FastAPI 托管：

| 层级 | 推荐选型 | 选型理由 |
| :--- | :--- | :--- |
| **前端框架** | React 19 + TypeScript + Vite | 生态成熟、打包体积小、构建速度极快 |
| **UI 与可视化** | Tailwind CSS + shadcn/ui + ECharts / Recharts | 视觉精致统一；图表库用于展示“弹幕密度曲线 / 高能热力图 / 过滤漏斗” |
| **后端框架** | Python 3.11+ + FastAPI + Pydantic v2 | 原生异步高并发，与 Python 爬虫、ASR、LLM 生态无缝衔接 |
| **数据持久化** | SQLite 3（WAL 模式）+ SQLAlchemy 2.0 (async) | 零配置单文件数据库，支持并发读写；架构预留连接串切换至 PostgreSQL |
| **异步调度** | 内置 `asyncio.Queue` + 持久化状态恢复 | 省去 Redis/Celery 部署负担；服务重启时自动将未完成任务标记为可重试 |
| **视频与字幕抓取** | `yt-dlp` + `FFmpeg` | 覆盖千余家视频站，自动处理 DASH/HLS 音视频流合并与多语言字幕提取 |
| **弹幕抓取** | 模块化站点适配器 + `httpx` + `protobuf` | `yt-dlp` 对中文站弹幕支持有限，独立适配器可精准抓取 B站分段 Protobuf、AcFun、Niconico 与 YouTube Live Chat |
| **语音转写 (ASR)** | 插件化：平台字幕优先 → 云端 Whisper API / 本地 `faster-whisper` 或 `SenseVoice` | 零成本优先复用平台 CC/AI 字幕；无字幕时按用户硬件与配置自动降级 |
| **LLM 统一接入** | 自研轻量适配器（基于 `openai` SDK + Gemini/Anthropic 原生扩展） | 依赖可控、流式输出稳定，轻松对接国内外所有 OpenAI 兼容服务及本地 Ollama |

---

## 三、核心功能模块详细设计

### 3.1 智能解析与多模式采集模块

#### 1. 平台适配器架构（Plugin-Style Adapters）
采用统一抽象基类 `BasePlatformAdapter`，通过正则路由自动匹配不同视频网站，方便后续无侵入扩展新平台：

- **预解析接口 (`probe`)**：提取平台标识、视频 ID（如 BV 号 / Video ID）、标题、UP 主/频道、封面、时长、分 P 列表、可用画质、可用字幕轨、是否支持弹幕。
- **首批重点支持平台**：
  - **Bilibili（核心）**：支持单 P / 多 P / 番剧；视频流采用 DASH 分离拉取与 FFmpeg 无损混流；弹幕优先调用分段 Protobuf 接口（`dm/web/seg.so`）获取全量历史/实时弹幕，异常时自动降级至旧版 XML 接口；内置 WBI 签名自动刷新。
  - **YouTube**：视频/字幕通过 `yt-dlp` 提取；“类弹幕”支持抓取 Live Chat Replay（直播回放聊天室）及高赞评论时间轴。
  - **AcFun / Niconico / 通用站点**：通过站点适配器抓取弹幕，其余 `yt-dlp` 支持的站点自动支持“仅视频 + 字幕”模式。

#### 2. 三种采集模式与参数配置

| 模式标识 | 页面名称 | 采集产物 | 典型应用场景 |
| :--- | :--- | :--- | :--- |
| `danmaku_only` | **仅爬取弹幕** | 原始弹幕 JSON/XML、清洗后弹幕 JSON/CSV/ASS、过滤统计报告 | 极速做口碑/舆情分析、提取高能片段、几乎不占磁盘与带宽 |
| `video_only` | **仅爬取视频** | MP4/MKV 视频文件（可选“仅提取音轨 MP3/M4A”以供转写）、外挂字幕 SRT/VTT | 视频存档、无弹幕教学/会议视频内容总结 |
| `both` | **视频 + 弹幕同爬** | 视频 + 字幕 + 原始/清洗弹幕 + 可选 ASS 弹幕字幕文件 | 深度视弹融合总结、本地离线带弹幕观看（支持 VLC/IINA 直接挂载 ASS） |

#### 3. 零繁琐配置与反爬礼仪
- **智能默认参数**：画质默认选择“兼顾体积与清晰度的 720P/1080P”，若用户勾选“仅用于 LLM 总结（节省空间）”，自动切换为“优先字幕 + 轻量音轨”，下载体积减少 90% 以上。
- **无 Cookie 开箱可用**：公开视频和基础弹幕默认免登录抓取；若用户需要抓取 1080P 高码率/4K、大会员内容或更全历史弹幕，可在设置页通过**扫码登录（如 B站 QR 码）**或**粘贴 Cookie**一键开启，系统自动检测凭证有效性并提示过期。
- **礼貌采集机制**：内置随机请求抖动（Jitter）、单站并发上限控制（默认并发 2）、指数退避重试（Exponential Backoff）与断点续传；同一 URL 重复提交时自动提示命中本地缓存，可选择“复用已有文件”或“强制重新抓取”。

---

### 3.2 弹幕垃圾信息多级过滤引擎（核心模块）

为了既彻底清除垃圾噪音，又避免误杀高价值吐槽与高能互动信号，系统设计了**四级漏斗式清洗管道**。所有原始弹幕均独立落盘（`raw_danmaku.json`），清洗规则随时可调并支持**秒级离线重洗**，无需再次请求目标网站。

```mermaid
flowchart LR
    RAW["原始全量弹幕 (Raw)"] --> L1["L1 文本规范化"]
    L1 --> L2["L2 规则与词库过滤"]
    L2 --> L3["L3 防刷屏与时间窗复读折叠"]
    L3 --> L4["L4 信息密度与语义过滤 (可选)"]
    L4 --> OUT["高信噪比弹幕 (Cleaned) + 清洗报告"]
```

#### L1：文本规范化预处理（Normalization）
- 统一全角转半角（NFKC 标准化），清除零宽字符、异常 Unicode 控制符与首尾多余空白。
- 识别并压缩恶意拉长重复字符（如 `哈哈哈哈哈哈哈哈哈哈` → 归一化展示为 `哈哈哈`，同时记录原始情绪倍率；`！！！！！！` → `！`）。
- 可选开启“繁简统一”，降低后续去重与大模型分词开销。

#### L2：规则与词库过滤（Deterministic Filter）
1. **广告与引流拦截（内置正则库）**：匹配微信号/QQ 群变体（含谐音/特殊符号拆分如 `v信`、`扣扣`、`加裙`）、推广外链、赌博/返利/卖课/代充/引流关键词。
2. **低质灌水与打卡拦截（可单独开关）**：过滤对理解内容无帮助的套话，如“第一”“前排”“火钳刘明”“热乎的”“打卡”“已三连”“下次一定”“来了来了”“签到”“借楼”等。
3. **无效字符特征拦截**：过滤纯数字（如 `1111`、`23333`、`66666` 可选保留为情绪统计或直接过滤）、纯标点符号（如 `？？？`、`......`）、长度小于 2 且无实义的碎片文本。
4. **引战、谩骂与剧透过滤**：内置基础敏感词/人身攻击词库；支持用户按视频类型（如悬疑剧/电影）临时开启“剧透拦截词”或导入自定义正则/词表（`.txt`）。

#### L3：刷屏检测与时间窗复读折叠（Anti-Flood & Smart Deduplication）
这是本系统区别于普通“一刀切删除”的核心设计：
1. **同发送者刷屏限流**：根据平台返回的加密发送者哈希（如 B站 `midHash`），若同一用户在 `10 秒` 内发送超过 `3 条` 内容相同或高度相似（编辑距离相似度 ≥ 0.8）的弹幕，判定为恶意刷屏，仅保留首条或整组丢弃。
2. **群体复读智能折叠（去噪不丢热度）**：在滑动时间窗口（默认 `15 秒`）内，将归一化后相同或高度相似的群体弹幕（例如 420 条“前方高能”“绷不住了”“这里讲错了”）**合并为 1 条代表弹幕**，并附加元数据字段：
   ```json
   {
     "time_sec": 312.5,
     "text": "前方高能",
     "repeat_count": 420,
     "window_span_sec": 12.4,
     "is_clustered": true
   }
   ```
   - **收益**：既把原本 420 条重复文本压缩为 1 条（节省 99% LLM Token），又精准向大模型传达了“312 秒处有 420 名观众同时反应强烈”的关键高能信号！

#### L4：信息密度与语义过滤（可选高级层）
- **轻量启发式评分**：结合文本长度、字符熵（过滤乱敲键盘如 `asdfghjkl`）、标点占比与实词比例计算信息分，在“严格模式”下剔除纯情绪发泄、仅保留含观点/科普/勘误/提问的高信息量弹幕。
- **可选小模型/LLM 批筛**：当用户希望对极吵杂视频进行精细提纯时，可勾选“AI 语义降噪”，由低成本快模型按批次（每批 200 条）快速筛除无关吵架与玩梗噪音。

#### 三档零配置预设策略对比

| 预设档位 | L1 规范化 | 广告/引流/恶意词 | 打卡/灌水模板 | 同人刷屏拦截 | 群体复读处理 | 信息密度/语义过滤 | 适用场景 |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: | :--- |
| **宽松** | 开启 | 严格拦截 | 关闭 | 开启 | 折叠保留计数 | 关闭 | 希望保留完整社区氛围与梗文化 |
| **标准（默认推荐）** | 开启 | 严格拦截 | 开启 | 开启 | 折叠保留计数 | 仅拦截乱码 | 绝大多数学习、评测、娱乐视频总结 |
| **严格** | 开启 | 严格拦截 | 开启 | 严格拦截 | 折叠并过滤纯情绪复读 | 开启信息密度筛 | 干货教程、专业科普、只需硬核观点与勘误 |

#### 清洗可视化报告
每次过滤完成后，系统生成结构化清洗报告，展示：
- 原始弹幕总数、清洗后有效条数、复读折叠压缩率、总 Token 预估节省比例；
- 各过滤原因分布漏斗（广告拦截数、灌水拦截数、同人刷屏数、复读折叠数、自定义规则命中数）；
- 支持在前端“已拦截样本抽查”抽屉中查看被过滤弹幕，防止误杀，并支持一键将某条加入白名单后点击“重新清洗”。

---

### 3.3 视频内容提取与时间轴对齐引擎

#### 1. 视频理解三路智能降级策略（省钱、省时、免配置）
为了在无字幕、无本地 GPU、或接入不同能力 LLM 时都能稳定总结视频，系统按以下优先级自动决策（用户也可在高级选项中手动指定）：

```mermaid
flowchart TD
    START["开始视频内容提取"] --> CHECK_SUB{"目标视频是否有平台 CC 或 AI 字幕?"}
    CHECK_SUB -- "有字幕 (优先)" --> USE_SUB["直接提取带时间戳字幕 (约2秒内 · 零算力成本)"]
    CHECK_SUB -- "无字幕" --> CHECK_MM{"当前 LLM 支持原生视频多模态且视频体积在限制内?"}
    CHECK_MM -- "是且用户启用多模态" --> DIRECT_MM["上传或直传视频与抽帧交由多模态 LLM (如 Gemini) 理解"]
    CHECK_MM -- "否" --> CHECK_ASR{"已配置 ASR 引擎 (云端 Whisper API 或本地 faster-whisper)?"}
    CHECK_ASR -- "是" --> RUN_ASR["FFmpeg 提取低码率音轨 -> ASR 生成带时间戳转录稿"]
    CHECK_ASR -- "否" --> FALLBACK["提示启用本地轻量化 ASR、切换多模态模型或降级为元数据加弹幕总结"]
```

- **可选关键帧视觉增强**：针对 PPT 课程、代码演示、产品评测类视频，支持按场景切换检测（FFmpeg `scene > 0.35`）或弹幕高能时刻自动抽取关键帧，配合多模态 LLM 读取画面中的图表、代码与价格参数，弥补纯语音字幕的视觉盲区。

#### 2. 视弹时间轴对齐与高能时刻检测（Timeline Alignment）
当模式为 `both` 或对弹幕进行深度分析时，系统将视频时长划分为均匀时间桶（默认每 `15~30 秒` 一桶，按视频总时长自适应调整）：
1. **高能峰值检测（Highlight Detection）**：计算每个时间桶的有效弹幕加权密度（含 `repeat_count` 折叠权重），利用移动平均与标准差计算 Z-score；当某时间桶热度显著高于均值（如 $Z \ge 1.8$）时，自动标记为**高能候选区间**。
2. **时间轴上下文打包**：将每个时间段内的“视频转录文本”与“该时段 Top-K 高权重/高信息量弹幕”结构化对齐：
   ```text
   [05:00 - 05:30]
   【视频讲述】这里我们对比了 A 和 B 两款方案的实测功耗，满载相差 18W……
   【弹幕反应】"实测没这么低吧(x34)" | "注意看右上角室温变了！(x19)" | "这波测评很严谨(x12)"
   ```
   这样 LLM 能够清晰识别“视频讲了什么”以及“观众发现了什么细节/槽点/勘误”。

---

### 3.4 可配置 LLM 总结与交互引擎

#### 1. 多厂商免折腾配置中心
系统内置主流提供商预设清单，用户选择提供商后自动带出默认 `Base URL` 与常用模型下拉建议，只需填入 `API Key`（本地模型甚至免 Key）即可使用：

| 提供商类型 | 预置代表服务 | 协议标准 | 特色优势 |
| :--- | :--- | :--- | :--- |
| **OpenAI 兼容云端** | OpenAI、DeepSeek、通义千问 (DashScope)、Kimi (Moonshot)、智谱 GLM、硅基流动、OpenRouter、Groq | OpenAI Chat Completions | 覆盖绝大多数国内外模型，配置格式完全统一 |
| **原生多模态扩展** | Google Gemini（支持直传视频/音轨/超大上下文） | Google GenAI SDK / OpenAI 兼容端点 | 超长上下文与原生视频画面理解，非常适合长视频直出总结 |
| **高推理写作扩展** | Anthropic Claude | Messages API | 长文本结构化归纳与文风细腻度优异 |
| **本地私有部署** | Ollama、LM Studio、vLLM | OpenAI 兼容 / Ollama API | 零 API 费用、完全离线隐私保护 |

- **多配置档案（Profiles）**：用户可保存多套 LLM 配置（例如“DeepSeek 日常速读”、“Gemini 深度看片”、“本地 Ollama 离线版”），并指定默认模型，也可在每次总结前一键切换。
- **高级参数（默认折叠）**：支持调整 `Temperature`、`Max Tokens`、`上下文长度上限`、`请求超时`、`自定义代理 URL` 与 `并发分片数`。
- **一键连通性检测与费用预估**：保存前可点击“测试连接”验证模型可用性与响应延迟；点击“生成总结”前自动计算待发送文本的近似 Token 数，并在界面提示预估消耗，避免超长视频意外爆额。

#### 2. 四种总结视图与可定制 Prompt 模板

| 总结范围 | 核心输出内容 |
| :--- | :--- |
| **仅视频内容总结** | 一句话核心主旨、结构化章节大纲（附可点击跳转的时间戳）、关键知识点/数据清单、结论与行动建议 |
| **仅弹幕内容总结** | 观众整体情绪与口碑倾向、TOP 高能时刻盘点（时间戳 + 弹幕触发原因）、高频热梗与关注焦点、核心争议/正反方观点汇总 |
| **视弹融合深度总结** | 结合视频内容与观众反应的“双重视角报告”：内容脉络 + 高能共鸣点 + **观众勘误/补充信息（Fact-Check）** + 创作者反馈洞察 |
| **多轮交互追问** | 总结生成后，支持基于同一份转录稿与清洗弹幕继续提问（例如：“视频里提到的第 3 个工具怎么安装？”“观众对结尾的反转怎么评价？”） |

- **内置可编辑 Prompt 场景模板**：
  1. `通用精华总结`（默认）
  2. `学习笔记与知识卡片`（适合网课/技术分享）
  3. `舆情与弹幕高能盘点`（适合热点/娱乐/评测复盘）
  4. `避坑与观众勘误提取`（专门抓取弹幕中指出的错漏与补充干货）
  5. `极简 30 秒速览`（3~5 条核心要点）
  - 支持用户新建、复制、导入/导出自定义 Prompt 模板，模板内置标准变量占位符（`{{video_title}}`、`{{transcript}}`、`{{danmaku_timeline}}`、`{{highlight_moments}}`）。

#### 3. 长内容分片与上下文控制策略（Map-Reduce）
面对 2 小时以上的超长视频或数万条有效弹幕，当输入 Token 超出模型安全窗口（默认取模型 `context_window * 0.7`）时，引擎自动触发**分级摘要策略**：
1. **Direct 模式（中短视频）**：单次完整注入，保证全局上下文连贯，成本最低。
2. **时间分段 Map-Reduce 模式（长视频）**：按时间章节切片（每片保留前后 30 秒重叠上下文），并发调用 LLM 生成局部摘要与局部高能事件（Map 阶段），再由 Reduce 阶段合并去重生成全局统一报告。
3. **流式输出（SSE Streaming）**：最终报告通过 Server-Sent Events 实时逐字推送至前端，降低等待焦虑，支持随时中断生成。

---

### 3.5 零繁琐配置体验设计（Zero-Config UX）

1. **首次打开即用**：无需注册登录、无需手动改配置文件。若暂未配置 LLM，用户依然可以立即使用**视频爬取、弹幕爬取、垃圾弹幕清洗与导出**功能；仅在点击“AI 总结”时弹出轻量引导抽屉，粘贴 API Key 即可秒启。
2. **三步完成采集与总结**：首页核心区域仅呈现一个干净的输入框（粘贴 URL）+ 三个直观切换胶囊（`仅弹幕` / `仅视频` / `视频 + 弹幕`）+ 一个开关（`完成后自动 AI 总结`），所有进阶设置（画质、过滤微调、Prompt、模型切换）默认使用最佳实践并收纳在可展开面板中。
3. **配置热生效**：所有 LLM 参数、过滤规则、并发数与存储清理策略修改后立即写入 SQLite 并热加载，**全程无需重启服务**。

---

## 四、前端页面结构与交互设计

### 4.1 信息架构（IA）

| 页面路由 | 页面名称 | 核心功能 |
| :--- | :--- | :--- |
| `/` | **工作台（首页）** | URL 粘贴与即时预解析、模式选择（仅弹幕/仅视频/同爬）、过滤预设选择、LLM 快捷开关、最近任务状态列表 |
| `/tasks/:id` | **任务详情与分析页** | 实时任务进度条；左侧可内嵌播放已下载视频（挂载清洗后弹幕）或展示时间轴热度图；右侧展示 AI 总结报告、弹幕清洗漏斗、高能时刻跳转与多轮追问对话框；支持一键导出 Markdown/JSON/CSV/ASS |
| `/library` | **历史资源库** | 按平台、模式、关键词、时间检索历史任务；批量删除/清理视频大文件（可保留轻量弹幕与总结记录以释放磁盘） |
| `/filters` | **弹幕过滤工作台** | 可视化管理三档预设、广告正则、灌水词库、自定义黑白名单；提供“文本测试沙盒”实时预览某批弹幕会被哪些规则命中 |
| `/settings` | **系统与 LLM 设置中心** | LLM 提供商配置与多档案管理、Prompt 模板编辑器、ASR 语音转写引擎设置、可选站点 Cookie/扫码授权、磁盘配额与清理设置 |

### 4.2 任务详情与分析页布局示意

```text
+----------------------------------------------------------------------------------+
|  DanmuLens   [工作台]  [资源库]  [过滤规则]  [LLM与设置]          [当前模型: DeepSeek v] |
+----------------------------------------------------------------------------------+
|  视频标题: 《2026 深度拆解某硬件架构》  [Bilibili]  [模式: 视频+弹幕]  [导出 v]     |
|  状态: 已完成 | 原始弹幕 14,820 -> 清洗后 2,140 (去噪压缩 85.6%)   [调整规则重洗]  |
+-----------------------------------------+----------------------------------------+
|  [视频预览 / 弹幕密度高能曲线]           |  [Tab: 融合总结 | 视频总结 | 弹幕总结] |
|  +-----------------------------------+  |  [模板: 通用精华 v]  [重新生成]         |
|  |       本地视频播放器 (带弹幕)      |  |  ------------------------------------  |
|  |          00:12:34 / 00:45:10      |  |  ## 一句话结论                          |
|  +-----------------------------------+  |  ...                                   |
|  弹幕密度与高能波峰图 (点击跳转播放器):  |  ## 高能时刻与观众反馈                  |
|   _   /\      ___      /\_              |  - [05:12] 实测数据对比 (热度 x420)    |
|  / \_/  \____/   \____/   \_            |    > 观众勘误: 注意测试环境温度不同     |
|                                         |  - [18:45] 拆机暴露散热短板 (热度 x618) |
|  [Tab: 清洗报告 | 有效弹幕 | 拦截样本]   |  ------------------------------------  |
|  广告: 312 | 灌水: 4,210 | 折叠: 8,158  |  [针对视频与弹幕继续提问...]    [发送]  |
+-----------------------------------------+----------------------------------------+
```

---

## 五、数据模型与存储设计

### 5.1 核心实体关系图（ER Diagram）

```mermaid
erDiagram
    TASKS ||--o| MEDIA_ASSETS : "produces"
    TASKS ||--o{ DANMAKU_RUNS : "has"
    TASKS ||--o{ SUMMARIES : "generates"
    FILTER_PRESETS ||--o{ DANMAKU_RUNS : "applied_to"
    LLM_PROFILES ||--o{ SUMMARIES : "used_by"
    PROMPT_TEMPLATES ||--o{ SUMMARIES : "formats"
    SUMMARIES ||--o{ CHAT_MESSAGES : "follow_ups"

    TASKS {
        string id PK
        string source_url
        string platform
        string video_uid
        string title
        string author
        int duration_sec
        string crawl_mode
        string status
        int progress
        string error_message
        datetime created_at
        datetime updated_at
    }

    MEDIA_ASSETS {
        string id PK
        string task_id FK
        string video_path
        string audio_path
        string subtitle_path
        string transcript_path
        string transcript_source
        string resolution
        int file_size_bytes
    }

    DANMAKU_RUNS {
        string id PK
        string task_id FK
        string preset_id FK
        string raw_file_path
        string cleaned_file_path
        string ass_file_path
        int raw_count
        int cleaned_count
        int folded_count
        json filter_stats_json
        datetime created_at
    }

    FILTER_PRESETS {
        string id PK
        string name
        boolean is_builtin
        json rules_json
        datetime updated_at
    }

    LLM_PROFILES {
        string id PK
        string name
        string provider
        string base_url
        string api_key_encrypted
        string model_name
        int context_window
        json default_params_json
        boolean is_default
    }

    PROMPT_TEMPLATES {
        string id PK
        string name
        string scope
        text system_prompt
        text user_prompt_template
        boolean is_builtin
    }

    SUMMARIES {
        string id PK
        string task_id FK
        string llm_profile_id FK
        string prompt_template_id FK
        string target_scope
        text content_markdown
        json highlights_json
        int prompt_tokens
        int completion_tokens
        string status
        datetime created_at
    }

    CHAT_MESSAGES {
        string id PK
        string summary_id FK
        string role
        text content
        datetime created_at
    }
```

### 5.2 本地目录与文件存储规范
所有运行期数据集中存放在单个挂载目录 `./data` 下，升级容器或迁移电脑时仅需备份该目录：

```text
data/
├── app.db                      # SQLite 数据库 (含 WAL 文件)
├── .secret.key                 # 本地自动生成的对称加密密钥 (权限 600)
├── tasks/
│   └── <task_id>/
│       ├── meta.json           # 视频原始元数据与封面路径
│       ├── cover.jpg           # 封面缓存
│       ├── video.mp4           # 爬取的视频文件 (仅 video_only / both 模式)
│       ├── audio.m4a           # 提取的轻量化音轨 (ASR 用)
│       ├── subtitle.srt        # 平台原始字幕
│       ├── transcript.json     # 标准化时间戳转录文本
│       ├── raw_danmaku.json    # 原始全量弹幕 (只读留存)
│       ├── clean_danmaku.json  # 清洗与折叠后的弹幕
│       └── danmaku.ass         # 可直接挂载播放器的 ASS 字幕文件
└── exports/                    # 临时打包导出目录 (定时自动清理)
```

---

## 六、核心 API 接口规范

后端提供统一的 `/api/v1` 前缀 RESTful API，长耗时任务状态与大模型输出统一采用 **SSE（Server-Sent Events）** 推送。

### 6.1 核心端点一览

| 方法 | 路径 | 功能说明 |
| :--- | :--- | :--- |
| `POST` | `/api/v1/probe` | 解析输入 URL，返回站点、标题、时长、可用画质、字幕与弹幕可用性 |
| `POST` | `/api/v1/tasks` | 创建采集任务（指定 `crawl_mode`、画质、过滤预设及可选自动总结参数） |
| `GET` | `/api/v1/tasks` | 分页查询任务列表（支持按模式、状态、平台、关键词过滤） |
| `GET` | `/api/v1/tasks/{task_id}` | 获取任务详情、媒体资源信息、清洗统计报告与已有总结列表 |
| `GET` | `/api/v1/tasks/{task_id}/events` | **SSE 订阅**：实时推送下载进度、清洗进度、转写进度与状态变更 |
| `POST` | `/api/v1/tasks/{task_id}/cancel` | 取消运行中的任务；`POST .../retry` 支持断点重试 |
| `DELETE` | `/api/v1/tasks/{task_id}` | 删除任务（支持参数 `keep_summary=true` 仅清理大体积视频文件） |
| `POST` | `/api/v1/tasks/{task_id}/danmaku/refilter` | 使用新过滤预设/自定义规则离线重洗已有 `raw_danmaku.json` |
| `GET` | `/api/v1/tasks/{task_id}/danmaku` | 分页查询清洗后弹幕、被拦截样本及按时间桶聚合的密度曲线数据 |
| `POST` | `/api/v1/tasks/{task_id}/summaries` | 触发 LLM 总结（支持 `video` / `danmaku` / `combined`）并建立流式输出 |
| `GET` | `/api/v1/summaries/{summary_id}/stream` | **SSE 订阅**：流式接收 LLM 生成的 Markdown 总结内容 |
| `POST` | `/api/v1/summaries/{summary_id}/chat` | 基于当前任务视频转录与清洗弹幕发起多轮追问（SSE 流式返回） |
| `GET` | `/api/v1/tasks/{task_id}/export` | 导出指定产物（`format=md\|json\|csv\|ass\|mp4`） |
| `GET/POST/PUT/DELETE` | `/api/v1/llm-profiles` | 管理 LLM 配置档案（接口响应对 `api_key` 强制脱敏） |
| `POST` | `/api/v1/llm-profiles/test` | 一键测试指定 LLM 配置的连通性、可用性与首字延迟（TTFT） |
| `GET/POST/PUT/DELETE` | `/api/v1/filter-presets` | 管理弹幕过滤预设与自定义词库/正则规则 |
| `POST` | `/api/v1/filters/preview` | 规则测试沙盒：输入样本弹幕与规则，即时返回命中详情 |
| `GET/PUT` | `/api/v1/settings` | 读写全局配置（并发数、存储上限、ASR 策略、可选站点凭证） |

### 6.2 关键请求与响应示例

**1. 创建爬取任务 (`POST /api/v1/tasks`)**
```json
{
  "url": "https://www.bilibili.com/video/BV1xxxxxxxxx",
  "crawl_mode": "both",
  "video_options": {
    "quality": "1080p",
    "audio_only": false,
    "download_subtitles": true
  },
  "danmaku_options": {
    "filter_preset_id": "preset_standard",
    "generate_ass": true
  },
  "auto_summarize": {
    "enabled": true,
    "scope": "combined",
    "llm_profile_id": "default",
    "prompt_template_id": "tpl_general"
  }
}
```

**2. 弹幕清洗报告数据结构（任务详情响应片段）**
```json
{
  "raw_count": 14820,
  "cleaned_count": 2140,
  "reduction_ratio": 0.8556,
  "breakdown": {
    "spam_ad_blocked": 312,
    "low_value_template_blocked": 4210,
    "same_user_flood_blocked": 528,
    "group_repeat_folded": 7630
  },
  "estimated_token_saved": 148500
}
```

---

## 七、项目目录结构规划

```text
danmulens/
├── frontend/                       # React + Vite + TypeScript 前端工程
│   ├── src/
│   │   ├── pages/                  # Workbench / TaskDetail / Library / Filters / Settings
│   │   ├── components/             # 播放器、高能热力图、清洗漏斗、Markdown 渲染器
│   │   ├── hooks/                  # SSE 流式订阅、任务状态管理
│   │   └── api/                    # 类型安全的 API 客户端
│   └── package.json
├── backend/                        # Python FastAPI 后端工程
│   ├── app/
│   │   ├── main.py                 # FastAPI 入口 + 静态前端托管 + 启动自检
│   │   ├── config.py               # 零配置默认项与路径管理
│   │   ├── db/                     # SQLite 异步引擎、ORM 模型、自动初始化迁移
│   │   ├── api/                    # RESTful 与 SSE 路由层
│   │   ├── services/
│   │   │   ├── task_queue.py       # 轻量异步队列与状态恢复
│   │   │   ├── crawlers/           # base.py / bilibili.py / youtube.py / acfun.py / ytdlp_wrapper.py
│   │   │   ├── danmaku/            # normalizer.py / rule_filter.py / flood_dedup.py / ass_exporter.py
│   │   │   ├── media/              # ffmpeg_utils.py / subtitle_extractor.py / asr_engine.py / timeline_aligner.py
│   │   │   └── llm/                # router.py / openai_compat.py / gemini_adapter.py / map_reduce.py / prompts.py
│   │   └── utils/                  # crypto.py (API Key 加密) / ssrf_guard.py / tokenizer.py
│   ├── resources/                  # 内置默认广告正则、灌水词库、Prompt 模板 JSON
│   └── pyproject.toml
├── Dockerfile                      # 多阶段构建（前端打包 + Python + FFmpeg 单镜像）
├── docker-compose.yml              # 开箱即用一键编排文件
└── README.md
```

---

## 八、部署与零配置启动方案

### 8.1 方案 A：Docker Compose 一键启动（强烈推荐）
镜像内已预装 `FFmpeg`、`yt-dlp` 与编译好的前端静态资源，用户无需配置 Python/Node 环境，两条命令即可访问：

```yaml
# docker-compose.yml
services:
  danmulens:
    image: danmulens/danmulens:latest
    container_name: danmulens
    ports:
      - "8000:8000"
    volumes:
      - ./data:/app/data
    environment:
      - TZ=Asia/Shanghai
      # 以下均为可选，不填也能直接启动并在 Web 界面配置
      - MAX_CONCURRENT_TASKS=2
      - DATA_RETENTION_DAYS=30
    restart: unless-stopped
```

启动后浏览器直接打开 `http://localhost:8000` 即可使用。

### 8.2 方案 B：本地源码一键启动（开发者 / 无 Docker 环境）
- **环境要求**：Python 3.11+、`uv`（或 pip）、Node.js 20+、`FFmpeg`（macOS 可通过 `brew install ffmpeg` 安装）。
- **一键脚本**：提供 `scripts/dev.sh` 与 `scripts/start.sh`，自动初始化虚拟环境、检测 `ffmpeg`、构建前端并拉起服务，无需手动编辑 `.env`。

---

## 九、非功能性需求、安全与合规说明

### 9.1 安全与稳定性设计
1. **凭证安全**：所有 LLM API Key 与可选站点 Cookie 使用应用启动时自动生成的本地密钥（`data/.secret.key`）经 Fernet（AES-128-CBC + HMAC-SHA256）加密后落库；后端接口仅返回脱敏掩码（如 `sk-****9a2f`），禁止在日志中打印明文凭证。
2. **SSRF 与命令注入防护**：
   - URL 预解析阶段严格校验协议（仅允许 `http`/`https`）与域名合法性，禁止访问内网保留 IP（如 `127.0.0.1`、`169.254.169.254`、`10.0.0.0/8`）；
   - 调用 `yt-dlp` 与 `FFmpeg` 时严格采用参数数组方式（`subprocess` 无 `shell=True`），并对导出文件名进行白名单清洗，杜绝路径穿越与命令注入。
3. **磁盘与资源保护**：设置可配置的本地存储软上限（默认如 `20 GB`）及媒体文件过期清理开关（支持“自动清理 N 天前的 MP4 原视频，但永久保留体积极小的清洗弹幕与 AI 总结报告”）。
4. **可观测性**：每个任务记录独立的结构化运行日志，前端任务详情页提供“查看诊断日志”折叠面板，遇到网络超时、站点风控或 LLM 限流时给出明确、可读的修复建议（而非原始堆栈报错）。

### 9.2 法律与平台合规边界
- **个人学习与研究定位**：本软件面向个人离线存档、无障碍阅读辅助与内容研究，不内置任何绕过付费墙/DRM 加密或破解私密内容的功能。
- **速率与风控友好**：强制限制单站请求频率与并发度，尊重目标站点接口规范，避免对源站造成服务压力。
- **版权提示**：在导出视频与报告页面明确提示用户遵守原平台服务条款及创作者版权协议，禁止将抓取内容用于未经授权的二次分发或商业牟利。

---

## 十、分阶段迭代开发路线图

为保证项目快速跑通并持续演进，建议按以下三个里程碑分阶段交付：

| 阶段 | 版本目标 | 核心交付物 | 验收标准 |
| :--- | :--- | :--- | :--- |
| **Phase 1 · MVP** | `v0.1` 核心闭环 | FastAPI + SQLite + React 单端口部署；支持 Bilibili 链接解析与三种模式（仅弹幕/仅视频/同爬）；实现 L1-L3 弹幕垃圾过滤与复读折叠；接入 OpenAI 兼容 LLM 实现流式总结；Docker 一键运行 | 粘贴任意 B 站链接，30 秒内完成弹幕抓取、清洗去噪并在界面流式生成带时间戳的总结报告 |
| **Phase 2 · 增强版** | `v0.5` 多站与融合洞察 | 扩展 YouTube / AcFun 适配器；引入平台字幕优先 + 本地 `faster-whisper` / 云端 Whisper ASR 降级链路；实现视弹时间轴对齐、高能密度曲线图与融合总结；新增 Gemini/Claude/Ollama 原生适配与多轮追问 | 无字幕视频可自动转写并结合弹幕高能区产出联合分析报告；支持切换至少 3 种模型厂商与离线重洗弹幕 |
| **Phase 3 · 完整版** | `v1.0` 体验打磨与批量化 | 支持多 P/合集批量入队、多模态关键帧画面理解、过滤规则测试沙盒、可选扫码登录增强画质、Markdown/PDF/ASS 多格式导出、磁盘配额自动清理 | 具备生产级容错与极简零配置体验，文档齐全，可直接对外开源或团队内部长期使用 |
