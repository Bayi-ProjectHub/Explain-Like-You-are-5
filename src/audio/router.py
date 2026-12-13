"""音频转写的 HTTP 接口。"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile

from .schemas import TaskResponse
from .service import (
    AudioTooLargeError,
    TaskNotFoundError,
    TranscriptionService,
    UnsupportedAudioFormatError,
)

router = APIRouter(prefix="/audio", tags=["audio"])


def _service(request: Request) -> TranscriptionService:
    return request.app.state.transcription_service


def _setting(request: Request, name: str, default: int) -> int:
    settings = getattr(request.app.state, "settings", None)
    return getattr(settings, name, default) if settings is not None else default


def _parse_glossary(raw: str | None, limit: int) -> list[str]:
    """接受 JSON 字符串数组或逗号分隔的术语表。"""
    if not raw or not raw.strip():
        return []
    raw = raw.strip()
    if raw.startswith("["):
        try:
            items = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=422,
                detail="glossary 必须是 JSON 字符串数组或逗号分隔字符串",
            ) from exc
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            raise HTTPException(status_code=422, detail="glossary 必须是字符串数组")
    else:
        items = raw.split(",")
    return [item.strip() for item in items if item.strip()][:limit]


@router.post("/transcriptions", status_code=202, response_model=TaskResponse)
async def create_transcription(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="音频文件"),
    language: str | None = Form(None, description="ISO 语言代码，如 zh、en；不传则自动识别"),
    hotwords: str | None = Form(None, description="空格分隔的术语热词，长度受 HOTWORDS_MAX_CHARS 限制"),
    glossary: str | None = Form(
        None,
        description="术语表：JSON 字符串数组或逗号分隔字符串。命中音近错误时自动纠正并记录 corrections",
    ),
) -> TaskResponse:
    """上传音频，返回任务 id；转写在后台进行，通过 GET 接口轮询结果。"""
    service = _service(request)
    hotwords = (hotwords or "").strip() or None
    max_hotwords = _setting(request, "hotwords_max_chars", 200)
    if hotwords is not None and len(hotwords) > max_hotwords:
        raise HTTPException(status_code=422, detail=f"hotwords 不能超过 {max_hotwords} 个字符")

    glossary_terms = _parse_glossary(glossary, _setting(request, "glossary_max_terms", 50))

    try:
        task = await service.submit(file, language=language)
    except UnsupportedAudioFormatError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except AudioTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc

    # 转写是 CPU 密集的同步操作，放进线程执行，避免阻塞事件循环
    background_tasks.add_task(
        asyncio.to_thread, service.process, task.task_id, language, hotwords, glossary_terms,
    )
    return task


@router.get("/transcriptions/{task_id}", response_model=TaskResponse)
async def get_transcription(request: Request, task_id: str) -> TaskResponse:
    """查询任务状态；status 为 completed 时 result 有值，failed 时 error 有值。"""
    try:
        return _service(request).get(task_id)
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc
