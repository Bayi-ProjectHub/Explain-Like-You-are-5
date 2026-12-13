"""转写结果的本地后处理。

顺序：简体化 → 中文词级合并 → 术语表纠错。全部是确定性规则，不调用外部模型。
"""

from __future__ import annotations

import logging
import re

from .schemas import Segment, TimedWord, TranscriptionResult

logger = logging.getLogger(__name__)

CJK_RE = re.compile(r"[\u3400-\u9fff]")


def _to_simplified(text: str) -> str:
    """繁体转简体。转换改变长度时放弃转换，避免时间戳对位失效。"""
    import zhconv

    converted = zhconv.convert(text, "zh-cn")
    if len(converted) != len(text):
        logger.warning("简繁转换改变了文本长度，保留原文：%r", text[:40])
        return text
    return converted


def simplify_result(result: TranscriptionResult) -> TranscriptionResult:
    """如果识别语言是中文，把整段文本、分句和词都转成简体。"""
    if not result.language or not result.language.lower().startswith("zh"):
        return result
    segments = [
        segment.model_copy(
            update={
                "text": _to_simplified(segment.text),
                "words": [
                    word.model_copy(update={"text": _to_simplified(word.text)})
                    for word in segment.words
                ],
            }
        )
        for segment in result.segments
    ]
    return result.model_copy(update={"text": _to_simplified(result.text), "segments": segments})


def _merge_segment_words(text: str, words: list[TimedWord]) -> list[TimedWord] | None:
    """用 jieba 把逐字 token 合并成词，按字符位置对应回原始 token 的时间。"""
    import jieba

    pieces = [piece for piece in jieba.cut(text) if piece.strip()]
    if not pieces:
        return None

    # 每个非空白字符对应到哪个原始 token
    char_tokens: list[int] = []
    for token_index, word in enumerate(words):
        for char in word.text:
            if char.strip():
                char_tokens.append(token_index)
    plain_text = "".join(char for word in words for char in word.text if char.strip())
    if plain_text != text.replace(" ", ""):
        return None

    merged: list[TimedWord] = []
    position = 0
    for piece in pieces:
        length = len(piece)
        span = char_tokens[position:position + length]
        if len(span) != length or position + length > len(char_tokens):
            return None
        merged.append(
            TimedWord(
                start=words[span[0]].start,
                end=words[span[-1]].end,
                text=piece,
            )
        )
        position += length
    if position != len(char_tokens):
        return None
    return merged


def merge_chinese_words(
    result: TranscriptionResult,
    extra_terms: list[str] | None = None,
) -> TranscriptionResult:
    """中文按 jieba 分词汇总；英文保持 whisper 的词 token。"""
    segments: list[Segment] = []
    for segment in result.segments:
        if not segment.words or not CJK_RE.search(segment.text):
            segments.append(segment)
            continue
        if extra_terms:
            import jieba

            for term in extra_terms:
                if len(term) >= 2:
                    jieba.add_word(term)
        merged = _merge_segment_words(segment.text, segment.words)
        segments.append(segment.model_copy(update={"words": merged}) if merged else segment)
    return result.model_copy(update={"segments": segments})


def postprocess(
    result: TranscriptionResult,
    *,
    zh_simplified: bool = True,
    glossary: list[str] | None = None,
    extra_terms: list[str] | None = None,
) -> TranscriptionResult:
    """执行完整后处理管道。"""
    from ..correction.glossary import apply_glossary

    if zh_simplified:
        result = simplify_result(result)
    result = merge_chinese_words(result, extra_terms=extra_terms)
    if glossary:
        result = apply_glossary(result, glossary)
    return result
