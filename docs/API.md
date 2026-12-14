# APIs

服务由 `src/serve.py` 启动，默认地址为 `http://127.0.0.1:8000`。交互式接口文档在 `/docs`。

## 通用约定

- 上传接口使用 `multipart/form-data`，JSON 接口使用 `application/json`。
- 时间单位均为秒。
- 错误响应通常为 FastAPI 默认的 `{"detail": ...}`。
- 任务状态保存在进程内存中，服务重启后丢失；只支持单个 worker。

## 健康检查

`GET /` 返回：

```json
{"message": "Welcome to Explain Like You're 5!", "status": "running"}
```

## 练习

### GET /practice/vocabulary

查询词库，可按领域和难度筛选。

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `category` | 否 | 领域 id，如 `society` |
| `difficulty` | 否 | `starter`、`intermediate` 或 `advanced` |

返回 `version`、`categories`（领域 id → 中英名称）、`terms`（术语列表）和 `limits`（`max_upload_mb`、`max_video_seconds`）。

### GET /practice/terms/random

随机抽取一个术语。参数同上，另可传 `exclude_id` 避开上一题。

返回一个完整的术语对象。没有符合条件的术语时返回 404，非法难度返回 422。

### POST /practice/submissions

上传讲解视频并创建练习任务。接口立即返回 202，处理在后台进行。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | `mp4`、`mov`、`webm`、`mkv` 或 `m4v` |
| `term_id` | 是 | 词库中的术语 id |
| `language` | 是 | `zh` 或 `en`，用于转写 |
| `presenter_ranges` | 否 | JSON 字符串，讲者出镜时段，如 `[{"start":5,"end":28}]`；范围外画面不参与分析 |

```bash
curl -F 'file=@explanation.mp4' -F 'term_id=goodharts-law' -F 'language=zh' \
  -F 'presenter_ranges=[{"start":5,"end":28}]' \
  http://127.0.0.1:8000/practice/submissions
```

返回 `PracticeTask`：

| 字段 | 说明 |
| --- | --- |
| `task_id` | 任务 id |
| `status` | 见下方任务状态 |
| `created_at` / `finished_at` | UTC 时间 |
| `term` | 抽中的术语快照 |
| `language` / `filename` | 提交信息 |
| `presenter_ranges` | 规范化后的讲者时段 |
| `result` | 完成后为转写结果 `TranscriptionResult` |
| `modules` | 各模块状态，见下 |
| `delivery_evidence` / `delivery_report` | 画面、声音证据与综合报告，结构见 [PRODUCT.md](PRODUCT.md#报告与时间轴) |
| `error` | 失败原因 |

任务状态按 `queued → extracting → transcribing → analyzing_delivery → completed` 推进。音轨提取或转写失败时进入 `failed`；画面或声音分析失败不会丢掉已有的转写，任务仍会 `completed`。

`modules` 的键为 `transcription`、`text_evaluation`、`video_evaluation`、`audio_evidence`、`delivery_report`，值为 `{status, message}`。`status` 可为 `completed`、`pending`、`failed`、`insufficient_evidence`。文本评分尚未接入练习，因此 `text_evaluation` 保持 `pending`。

| 状态码 | 情况 |
| --- | --- |
| 413 | 视频超过 `MAX_UPLOAD_MB` |
| 415 | 扩展名不支持或文件为空 |
| 422 | 术语不存在、语言非法或 `presenter_ranges` 格式错误 |

上传的视频和提取出的 WAV 在处理结束后删除。

### GET /practice/submissions/{task_id}

返回同一个 `PracticeTask`，用于轮询。任务不存在（包括服务重启后）返回 404。

## 音频转写

### POST /audio/transcriptions

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | `wav`、`mp3`、`m4a`、`flac`、`ogg`、`opus`、`webm` 或 `aac` |
| `language` | 否 | ISO 语言代码，如 `zh`、`en`；不传则自动识别 |
| `hotwords` | 否 | 空格分隔的术语热词，作为解码偏置；长度受 `HOTWORDS_MAX_CHARS` 限制 |
| `glossary` | 否 | 术语表，JSON 字符串数组（如 `["奖励函数"]`）或逗号分隔字符串；命中音近错误时自动纠正 |

立即返回 202 和 `TaskResponse`。扩展名不支持返回 415，超过大小上限返回 413，热词超长或术语表格式错误返回 422。

### GET /audio/transcriptions/{task_id}

返回 `TaskResponse`：

| 字段 | 说明 |
| --- | --- |
| `task_id` | 任务 id |
| `status` | `queued`、`processing`、`completed` 或 `failed` |
| `created_at` / `finished_at` | UTC 时间 |
| `result` | 完成后的 `TranscriptionResult` |
| `error` | 失败原因 |

`TranscriptionResult` 包含：

| 字段 | 说明 |
| --- | --- |
| `text` | 整段文本；中文默认已转成简体 |
| `language` / `language_probability` | 识别语言与置信度 |
| `duration` | 音频时长（秒） |
| `segments` | 分句列表，每个分句有 `id`、`start`、`end`、`text`、`words` |
| `segments[].words` | 词级时间戳，每个词有 `start`、`end`、`text`；中文按 jieba 分词合并，英文是 whisper 词 token |
| `corrections` | 术语表纠错记录，每条有 `segment_index`、`start`、`end`、`original`、`corrected`、`method`；无纠错时为空 |

纠错只改写 `text` 和 `segments[].text`，`segments[].words` 保留 whisper 的原始词 token，二者长度可能不一致。

转写完成后上传文件删除。任务不存在返回 404。

## 文本评测

### POST /evaluations

同步调用 DeepSeek，需要配置 `DEEPSEEK_API_KEY`。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `topic` | 是 | 1–300 字符 |
| `transcript` | 是 | 讲解文本 |
| `language` | 否 | `zh`（默认）或 `en` |
| `audience` | 否 | 目标听众，默认 `初学者 / beginners` |
| `key_points` | 否 | 希望覆盖的要点，字符串数组 |
| `reference_notes` | 否 | 参考资料或补充说明 |

```bash
curl -s -X POST http://127.0.0.1:8000/evaluations \
  -H "Content-Type: application/json" \
  -d '{"topic": "机会成本", "transcript": "这里放讲解文本", "language": "zh"}'
```

返回内容：

- `language` 和 `topic`
- `knowledge`：`accuracy`、`completeness`、`logic`、`depth`、`examples`
- `speaking`：`clarity`、`coherence`、`conciseness`、`organization`
- 每个维度是 `DimensionResult`：`score`（0–100）、`rationale`、`evidence`（`quote`、`explanation`）和 `suggestions`
- `strengths`、`priority_improvements`、`transcription_uncertainties`
- `overall_score`、`knowledge_score`、`speaking_score`

错误：缺少 API key 返回 503，请求体校验失败返回 422，上游限流返回 429，连接或上游错误返回 502。请求同步执行，超时 120 秒，不排队。分数是 LLM 估计，不是客观测量。

## 单独分析视频画面

### POST /video/analyses

只分析画面，不转写、不评测。请求会等到分析结束再返回。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | 视频文件，可以没有音轨 |
| `presenter_ranges` | 否 | 讲者出镜时段，格式同上 |

返回 `VisualEvidence`：`schema_version`、`model`、`sample_hz`、`video_offset_seconds`、`sampled_frames`、`tracking_sources`、`selected_playback_ranges`、`coverage_target`、`coverage`、`windows`、`events`。事件时间加上 `video_offset_seconds` 得到播放器时间。字段含义和测量限制见 [AGENTS.md](../AGENTS.md#delivery-analysis-module)。

需要配置 `VIDEO_MODEL_PATH`，否则返回 503。其他错误：413 文件过大、415 格式不支持或空文件、422 时段错误或无法读取画面、500 分析失败。

## 环境变量

服务使用以下环境变量：`src/config.py` 读取前几项，其余由对应模块读取。表中是未设置环境变量时的代码默认值；[`.env.example`](../.env.example) 是一份本地示例，复制后其中的值会覆盖这些默认值。本地开发通过 `--env-file .env` 加载。

| 变量 | 代码默认 | 用途 |
| --- | --- | --- |
| `MAX_UPLOAD_MB` | `200` | 单个上传大小上限 |
| `MAX_VIDEO_SECONDS` | `600` | 练习解码音轨的时长上限；画面分析也在此秒数停止 |
| `UPLOAD_DIR` | `data/uploads` | 上传临时目录 |
| `WHISPER_MODEL` | `small` | faster-whisper 模型 |
| `WHISPER_DEVICE` | `cpu` | `cpu` 或 `cuda` |
| `WHISPER_COMPUTE_TYPE` | `int8` | 量化类型 |
| `HF_ENDPOINT` | 未设置 | Hugging Face 镜像 |
| `WORD_TIMESTAMPS` | `true` | 是否输出词级时间戳 |
| `ZH_SIMPLIFIED` | `true` | 中文结果是否统一转简体 |
| `HOTWORDS_MAX_CHARS` | `200` | `hotwords` 字段长度上限 |
| `GLOSSARY_MAX_TERMS` | `50` | 术语表最多使用的术语数 |
| `DEEPSEEK_API_KEY` | 未设置 | 文本评测密钥 |
| `EVALUATION_MODEL` | `deepseek-flash` | 文本评测模型 |
| `VIDEO_MODEL_PATH` | 未设置 | Holistic 模型路径；未设置时跳过画面分析 |
| `VIDEO_FACE_MODE` | `adaptive` | `adaptive` 或 `dedicated` |
| `VIDEO_RTMW_*` | 未设置 | 可选的 RTMW 身体模型配置，由 `src/delivery/wholebody.py` 读取 |
