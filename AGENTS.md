# AGENTS.md
This file provides instructions and information for coding agents working on this project.

## Project Context
*Explain Like You're 5 (讲解师)* is a student-led project for fun, not a serious commercial software where thousands of users request in the meantime.
The project aims to help users improve their autonomous learning, explanation, and presentation skills through short learning and presentation tasks.

## Architecture and Pipeline
This project is in its very early developing stage for now. The roadmap isn't fixed.

The initial idea is: pick a term -> user do research under given time -> record and upload a video of user explaining the term -> evaluate and give advice based on the video.

The core modules are audio processing and transcribing, text processing and evaluating, and video processing and evaluating. The practice flow connects them into a user-facing product.

## Audio Module

Implemented in `src/audio/`:

- `schemas.py` — 数据模型（`TranscriptionResult`、`Segment`、`TimedWord`、`Correction`、`TaskResponse`）
- `engine.py` — 转写引擎抽象 `Transcriber`（`transcribe(audio_path, language, hotwords) -> TranscriptionResult`）与本地 `FasterWhisperTranscriber`。要换云端服务时实现同一接口即可；词级时间戳由 `WORD_TIMESTAMPS` 控制。
- `service.py` — 任务生命周期管理（上传落盘、排队、转写、后处理、清理、错误记录）。后处理顺序为：中文简体化 → jieba 词级合并 → 术语表纠错。
- `router.py` — 异步 HTTP 接口：`POST /audio/transcriptions` 上传并立即返回 `202` 和 `task_id`，支持 `hotwords`、`glossary`；`GET /audio/transcriptions/{task_id}` 轮询结果。字段与状态码见 [docs/API.md](docs/API.md#音频转写)。
- `src/correction/` — 术语表纠错，只在传入术语表范围内替换音近错误（中文拼音、英文 Soundex + 编辑距离），每条修改写入 `Correction`。它不是自由纠错，不做句子改写。
- 配置在 `src/config.py`，全部来自环境变量；完整列表和默认值见 [docs/API.md](docs/API.md#环境变量)。

已知限制：任务状态存在进程内存里（单进程，服务重启丢任务）；上传的音频转写完成后即删除，不保留；术语表纠错依赖传入的术语表，词表外错误不会被修正。

## Text Evaluation Module

Implemented in `src/evaluation/`:

- `schemas.py` — 评测结果模型：`knowledge`（accuracy / completeness / logic / depth / examples）与 `speaking`（clarity / coherence / conciseness / organization）九个维度，每维是 `DimensionResult`（score 0–100、rationale、evidence 原文引用、suggestions），另含 `overall_score`、`knowledge_score`、`speaking_score`。`extra="forbid"`，字段不容增减。
- `prompts.py` — 系统提示词与 `build_user_prompt(...)`。评分权重写在提示词里（knowledge 70%、speaking 30%），模型必须按权重算总分。
- `evaluator.py` — `TextEvaluator.evaluate(topic=..., transcript=..., language=..., audience=..., key_points=..., reference_notes=...) -> EvaluationResult`。通过 OpenAI SDK 调用 DeepSeek（`https://api.deepseek.com`），用 Pydantic JSON Schema 约束返回结构，再做一次 `model_validate` 校验。
- `router.py` — 提供 `POST /evaluations`；请求字段、错误码和响应结构见 [docs/API.md](docs/API.md#文本评测)。

已知限制：只做文本评测，无法判断发音、语调、语速、表情等纯音频/视频信号；分数是 LLM 估计而非客观事实，`evidence` 暂未校验是否真的是转写原文子串；请求同步执行（超时 120 秒），不做排队；无鉴权与用量配额。

## Delivery Analysis Module

`src/delivery/` 负责画面和声音分析。练习流程在转写后调用这个模块来生成报告。只想测试画面时，用独立的 `POST /video/analyses`，字段和错误码见 [docs/API.md](docs/API.md#单独分析视频画面)。

- `router.py` — `POST /video/analyses` 接收视频和可选的 `presenter_ranges`，等待分析结束后返回 `VisualEvidence`。处理结束后删除临时文件。
- `upload.py` — 两个视频入口共用的上传保存逻辑。
- 项目根的 `video_demo/` — 独立的静态试用页，入口是 `/video-demo/`。
- `schemas.py` — `DeliveryEvidence`（画面统计、声音记录和音轨偏移）与 `DeliveryReport`（`schema_version=2`）。
- `video.py` — `analyze_video`。用 MediaPipe Holistic 处理视频。
- `landmarks.py` — 可选补充检测器。
- `scripts/download_models.py` — 下载模型到 `data/models/`；默认只取必需的 Holistic，`--all` 才下载专用 Face、Pose Heavy、Hand 回退模型。
- `wholebody.py` — 可选 RTMW 单人身体模型。
- `audio.py` — 在已提取的 16 kHz WAV 上算 50 ms RMS：记录低能量段 `A…`（`quiet_seconds`）、按转写分句估算语速（`han_characters_per_minute` / `latin_words_per_minute`），并按 2 秒窗口输出 `L…` 的 `rms_dbfs`。
- `clock.py` — 读取容器起点到首条音轨样本的偏移。
- `report.py` — 保留两条时间轴，按时间重叠把画面事件连到转写（分句精度）和声音记录。

报告字段：

| 字段 | 时间零点与内容 |
| --- | --- |
| `delivery_report.video` | 首个有时间戳的视频帧。每条 `E…` 带起止时间、测量值和同期转写引用，并引用重叠的 `A…` / `L…` 记录。 |
| `delivery_report.audio` | 解码后 WAV 的首样本。保留 `A…` 低能量段与可算语速区间。 |
| `delivery_report.audio_levels` | 同一 WAV 时间轴；每个连续 2 秒窗口（末段可能更短）的 `rms_dbfs`。 |
| `delivery_report.transcript` | 同一 WAV 时间轴；完整文本与分句起止。 |
| `delivery_report.sync` | 给轨道时间加 `audio_to_playback_seconds` / `video_to_playback_seconds` 得到播放器时间。 |
| `delivery_evidence.visual` | 抽样帧数、检测范围、各项覆盖率（目标 85%，分母是抽样帧）、补充模型命中次数（`tracking_sources`）和分段统计。 |

画面记录里的 `speech` 仍是转写（音轨）时间：匹配时先把画面区间换算到音轨时间，再把重叠分句附在事件上，不会把整句当成精确词位。两个偏移都按首样本计算。

测量是 2D 画面估算：横轴向右为正、竖轴向下为正；手腕和肩部位移以肩宽为单位，躯干侧倾取肩部中心与臀部中心连线的角度，面部使用 blendshape 系数。无法判断情绪、手指形状、指向目标、身体纵深转动或说话人身份；镜头移动、低画质和多人素材会降低可信度。多人素材需要用户用 `presenter_ranges` 手工排除观众镜头，待办见下方的“how to test与已知问题”。

### how to test与已知问题

- 先人工标出讲者镜头，确认脸和手是否入镜，再查覆盖率和误报。讲者出镜时段和整条剪辑分别计算覆盖率；画外的手无法跟踪，配图和观众特写也可能看不到讲者。
- 用五类视频分别验收：稳定单人正面、侧面、手出画、背光、观众切镜。双人节目需要目标身份关联；目前只能手工排除镜头，仍需多人跟踪和样本标注，才适合自动区分讲者。
- 镜头运动和低画质会让测量失准。后续可先做摄像机运动补偿，再校准手势幅度；表达分析可以把本地导出的 JSON 交给后续模块。
- 如果源音轨中间的时间戳有跳变，提取 WAV 时又压缩了间隙，后面的时间换算可能对不上，需要逐段换算。

## User-facing Product Module

- `web/` — 同源静态用户端，入口 `/app/`，使用原生 HTML/CSS/JS，无额外构建依赖。原来的 `/` JSON 健康响应及 `/audio/*` 接口保持兼容。
- `src/practice/vocabulary.json` — 36 个中英配对概念，6 类领域、3 档难度；`vocabulary.py` 负责加载校验与随机抽题。
- `src/practice/media.py` 用 PyAV 提取单声道 16 kHz WAV。`src/delivery/clock.py` 单独读取音轨起点，供报告换算时间。
- `src/practice/service.py` 先调用 `TranscriptionService` 转写，再把画面动作和声音记录写进本地报告。任务逐个处理，状态为 `queued | extracting | transcribing | analyzing_delivery | completed | failed`。看到 `completed` 就可以读取转写。画面分析等步骤的结果在 `modules` 里。
- `src/practice/router.py` — 词库查询、随机抽题和练习提交/查询接口；字段和错误码见 [docs/API.md](docs/API.md#练习)。
- 练习任务会调用 `src/delivery/` 分析画面和声音；模块细节与待办见上节 Delivery Analysis Module。文本评分可单独调用 `POST /evaluations`。
- 任务记录仍为进程内存，仅支持单 worker；服务重启丢任务。页面使用 `sessionStorage` 保存当前练习，文件需重新选择，不保存原视频。

## Testing

```bash
uv run pytest -q                                 # 单元与接口测试，使用假转写引擎
RUN_INTEGRATION=1 uv run pytest -m integration   # 真实 Whisper 模型，需联网
node --check web/app.js                          # 可选，检查前端语法
```

- `tests/test_audio_quality.py` 用假数据验证简繁转换、jieba 词级合并和术语表纠错（含不误改正确词）。
- `tests/test_visual_evidence.py` 用合成关键点验证动作汇总、切镜和模型切换。
- `tests/test_practice.py` 用 PyAV 生成真实容器验证媒体提取、时间轴对齐、错误响应和文件清理，并用无声视频验证独立接口。
- `tests/test_evaluation_schemas.py` 只测数据模型，不调用付费 API。
- 测试不代表真实模型准确率；真实模型验证需另行记录使用的模型和视频来源。

## Engineering
1. Keep It Simple — Prefer straightforward implementations over unnecessary abstractions or complex architectures.
2. Be pragmatic
3. Modular Design — Keep audio, text, and video processing modules logically independent.

## Development Guidelines

### Before Making Changes
1. Read relevant documentation.
2. After pulling or merging, review `git log` and `git diff` for changes related to the modules you are about to touch. Verify the current implementation before describing it; do not rely on old docs, old branches, or memory.
3. Inspect the existing implementation and understand the current module boundaries.

### Implementation Principles
1. Prioritize readability for humans. Avoid overly concise or abstract expressions that make code difficult to understand.
2. Add type hints where appropriate.
3. Write comments for non-obvious logic, design decisions, or variables. Use Chinese or English as appropriate.
4. Keep configuration separate from source code.
5. Never hardcode API keys, tokens, or other credentials.
6. Handle expected errors explicitly
7. Stay within the requested scope, reuse existing code where appropriate, and avoid unrelated refactoring.
8. Design Consistency: Follow existing project conventions and architecture. Explain significant design decisions when necessary.

### After Making Changes
1. Run relevant tests or checks to verify the implementation.
2. Report what was changed and any known limitations.
3. Identify any changes to shared interfaces, dependencies, or architecture.
4. Update relevant documentation (including this file AGENTS.md) to reflect the actual implementation and any changed interfaces or decisions.
5. If an API, status, configuration variable, or file path changes, update docs/API.md and the module notes here together.
