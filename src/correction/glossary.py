"""术语表纠错。

只修正术语表中的词：中文按拼音（声调无关、模糊声母）匹配，英文按 Soundex
加编辑距离匹配。原词已经在术语表里时不替换；每条修改都记录在 corrections 里。
"""

from __future__ import annotations

import logging
import re

import jieba

from ..audio.schemas import Correction, Segment, TranscriptionResult
from .phonetics import edit_distance, normalized_pinyin, soundex

logger = logging.getLogger(__name__)

CJK_RUN_RE = re.compile(r"[\u3400-\u9fff]+")
LATIN_WORD_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")

# 单个分句最多修正多少处，防止一条规则把整段文本改乱
_MAX_CORRECTIONS_PER_SEGMENT = 5


def _prepare_terms(
    terms: list[str], limit: int,
) -> tuple[set[str], dict[str, list[str]], dict[str, list[str]]]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for term in terms:
        term = term.strip()
        if not term or term in seen:
            continue
        seen.add(term)
        cleaned.append(term)
        if len(cleaned) >= limit:
            break

    zh_map: dict[str, list[str]] = {}
    en_map: dict[str, list[str]] = {}
    for term in cleaned:
        if CJK_RUN_RE.search(term):
            key = normalized_pinyin(term)
            if key:
                zh_map.setdefault(key, []).append(term)
        elif LATIN_WORD_RE.fullmatch(term) and len(term) >= 3:
            key = soundex(term)
            if key:
                en_map.setdefault(key, []).append(term)
    return seen, zh_map, en_map


def _chinese_corrections(
    text: str, cleaned: set[str], zh_map: dict[str, list[str]], lengths: list[int],
) -> list[tuple[int, int, str, str]]:
    corrections: list[tuple[int, int, str, str]] = []
    for match in CJK_RUN_RE.finditer(text):
        run = match.group()
        base = match.start()
        # 只在 jieba 词边界上替换，避免把"寒暑假"里的"寒暑"改成"函数"
        boundaries = {0}
        cursor = 0
        for word in jieba.cut(run):
            cursor += len(word)
            boundaries.add(cursor)
        position = 0
        while position < len(run):
            replaced = False
            for length in lengths:
                if position + length > len(run):
                    continue
                if position not in boundaries or position + length not in boundaries:
                    continue
                window = run[position:position + length]
                if window in cleaned:
                    continue
                candidates = zh_map.get(normalized_pinyin(window))
                if candidates:
                    corrections.append((base + position, base + position + length, window, candidates[0]))
                    position += length
                    replaced = True
                    break
            if not replaced:
                position += 1
    return corrections


def _english_corrections(
    text: str, cleaned: set[str], en_map: dict[str, list[str]],
) -> list[tuple[int, int, str, str]]:
    corrections: list[tuple[int, int, str, str]] = []
    for match in LATIN_WORD_RE.finditer(text):
        word = match.group()
        if word in cleaned or len(word) < 3:
            continue
        for term in en_map.get(soundex(word), []):
            if term[0].lower() != word[0].lower():
                continue
            if edit_distance(word.lower(), term.lower()) <= 2:
                corrections.append((match.start(), match.end(), word, term))
                break
    return corrections


def _apply(text: str, corrections: list[tuple[int, int, str, str]]) -> str:
    result = text
    for start, end, _, corrected in sorted(corrections, key=lambda item: item[0], reverse=True):
        result = result[:start] + corrected + result[end:]
    return result


def apply_glossary(
    result: TranscriptionResult, terms: list[str], limit: int = 50,
) -> TranscriptionResult:
    """把术语表中的音近错误替换为术语，返回带 corrections 的新结果。"""
    cleaned, zh_map, en_map = _prepare_terms(terms, limit)
    if not cleaned:
        return result
    lengths = sorted({len(term) for term in cleaned if CJK_RUN_RE.search(term)}, reverse=True)

    segments: list[Segment] = []
    new_corrections: list[Correction] = []
    replacements: list[tuple[str, str]] = []
    for index, segment in enumerate(result.segments):
        corrections = _chinese_corrections(segment.text, cleaned, zh_map, lengths)
        corrections += _english_corrections(segment.text, cleaned, en_map)
        corrections = corrections[:_MAX_CORRECTIONS_PER_SEGMENT]
        if not corrections:
            segments.append(segment)
            continue
        segments.append(segment.model_copy(update={"text": _apply(segment.text, corrections)}))
        for start, end, original, corrected in corrections:
            new_corrections.append(
                Correction(
                    segment_index=index,
                    start=start,
                    end=end,
                    original=original,
                    corrected=corrected,
                    method="glossary",
                )
            )
            replacements.append((original, corrected))

    if not new_corrections:
        return result

    text = result.text
    for original, corrected in replacements:
        text = text.replace(original, corrected, 1)
    logger.info("术语表纠错 %d 处", len(new_corrections))
    return result.model_copy(
        update={
            "text": text,
            "segments": segments,
            "corrections": [*result.corrections, *new_corrections],
        }
    )
