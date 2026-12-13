"""简体化、词级合并与术语表纠错的单元测试。"""

from __future__ import annotations

from src.audio.postprocess import merge_chinese_words, simplify_result
from src.audio.schemas import Segment, TimedWord, TranscriptionResult
from src.correction.glossary import apply_glossary


def _result(text: str, language: str = "zh", words: list[TimedWord] | None = None) -> TranscriptionResult:
    return TranscriptionResult(
        text=text,
        language=language,
        segments=[Segment(id=0, start=0.0, end=1.0, text=text, words=words or [])],
    )


def test_simplify_traditional_chinese() -> None:
    result = _result("古特哈特定律由英國的經濟學家提出")

    simplified = simplify_result(result)

    assert simplified.text == "古特哈特定律由英国的经济学家提出"
    assert simplified.segments[0].text == simplified.text


def test_simplify_ignores_english() -> None:
    result = _result("This is a test.", language="en")

    assert simplify_result(result).text == "This is a test."


def test_merge_chinese_words_by_character_tokens() -> None:
    segment = Segment(
        id=0,
        start=0.0,
        end=2.0,
        text="奖励函数",
        words=[
            TimedWord(start=0.0, end=0.5, text="奖"),
            TimedWord(start=0.5, end=1.0, text="励"),
            TimedWord(start=1.0, end=1.5, text="函"),
            TimedWord(start=1.5, end=2.0, text="数"),
        ],
    )
    result = TranscriptionResult(text="奖励函数", language="zh", segments=[segment])

    merged = merge_chinese_words(result, extra_terms=["奖励函数"])
    words = merged.segments[0].words

    assert "".join(word.text for word in words) == "奖励函数"
    assert words[0].start == 0.0
    assert words[-1].end == 2.0
    assert all(word.start < word.end for word in words)


def test_merge_falls_back_when_tokens_do_not_match_text() -> None:
    segment = Segment(
        id=0,
        start=0.0,
        end=1.0,
        text="奖励函数",
        words=[TimedWord(start=0.0, end=1.0, text="错")],
    )
    result = TranscriptionResult(text="奖励函数", language="zh", segments=[segment])

    merged = merge_chinese_words(result)

    assert [word.text for word in merged.segments[0].words] == ["错"]


def test_glossary_corrects_chinese_homophone() -> None:
    result = _result("奖励寒暑很重要")

    corrected = apply_glossary(result, ["奖励函数"])

    assert corrected.text == "奖励函数很重要"
    assert corrected.segments[0].text == "奖励函数很重要"
    assert len(corrected.corrections) == 1
    correction = corrected.corrections[0]
    assert correction.original == "奖励寒暑"
    assert correction.corrected == "奖励函数"
    assert correction.start == 0
    assert correction.end == 4


def test_glossary_does_not_touch_correct_words() -> None:
    result = _result("奖励函数很重要")

    corrected = apply_glossary(result, ["奖励函数"])

    assert corrected.text == "奖励函数很重要"
    assert corrected.corrections == []


def test_glossary_respects_word_boundaries() -> None:
    result = _result("寒暑假到了")

    corrected = apply_glossary(result, ["函数"])

    assert corrected.text == "寒暑假到了"
    assert corrected.corrections == []


def test_glossary_corrects_english_soundalike() -> None:
    result = _result("This is a buck.", language="en")

    corrected = apply_glossary(result, ["bug"])

    assert corrected.text == "This is a bug."
    assert corrected.corrections[0].original == "buck"


def test_glossary_does_not_over_correct_english_words() -> None:
    result = _result("I read a book.", language="en")

    corrected = apply_glossary(result, ["bug"])

    assert corrected.text == "I read a book."
    assert corrected.corrections == []
