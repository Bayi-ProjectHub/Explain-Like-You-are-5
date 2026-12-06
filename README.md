# 讲解师 Explain Like You're 5

通过「选术语 → 限时自主研究 → 录制讲解视频 → AI 反馈」，帮助用户扩展知识面，并练习自主学习、表达与演讲能力。

Given a term, the user researches it on their own, explains it on camera, and gets feedback on the recording. The project targets self-learning, expression, and presentation skills in multiple languages.

## 文档

- [docs/API.md](docs/API.md) — HTTP 接口、请求与响应字段、错误码和环境变量。
- [docs/PRODUCT.md](docs/PRODUCT.md) — 用户流程、词库维护、报告时间轴和使用边界。
- [AGENTS.md](AGENTS.md) — 给 coding agent 的架构、实现细节和开发约定。

## 快速开始

需要 [uv](https://docs.astral.sh/uv/) 和 Python 3.12+。

```bash
uv sync
cp .env.example .env                        # 按需填写 DEEPSEEK_API_KEY 等
uv run python scripts/download_models.py    # 画面分析模型，已存在时跳过
uv run uvicorn src.serve:app --reload --env-file .env --port 8000
```

- 练习页：<http://127.0.0.1:8000/app/>
- 画面分析试用页：<http://127.0.0.1:8000/video-demo/>
- 接口文档：<http://127.0.0.1:8000/docs>

首次转写会下载 Whisper 模型。没有配置 `VIDEO_MODEL_PATH` 时，练习仍会完成转写和声音分析，只跳过画面分析。

## 项目结构

- `src/audio/` — 音频转写（faster-whisper），异步任务。
- `src/evaluation/` — 文本评测（DeepSeek）。
- `src/delivery/` — 画面与声音证据、综合报告。
- `src/practice/` — 练习编排与中英词库。
- `web/`、`video_demo/` — 原生 HTML/CSS/JS 页面，无需构建。
- `scripts/download_models.py` — 下载画面分析模型到 `data/models/`。
