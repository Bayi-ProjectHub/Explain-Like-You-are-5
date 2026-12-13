"""发音匹配工具：中文用拼音，英文用 Soundex 加编辑距离。"""

from __future__ import annotations

import re

# 常见模糊音：只处理平舌/翘舌，避免过度放宽导致误纠
_FUZZY_INITIALS = (("zh", "z"), ("ch", "c"), ("sh", "s"))

_SOUNDEX_CODES = {
    "b": "1", "f": "1", "p": "1", "v": "1",
    "c": "2", "g": "2", "j": "2", "k": "2", "q": "2", "s": "2", "x": "2", "z": "2",
    "d": "3", "t": "3",
    "l": "4",
    "m": "5", "n": "5",
    "r": "6",
}


def normalized_pinyin(text: str) -> str:
    """返回声调无关、模糊声母归一化后的拼音串。"""
    from pypinyin import lazy_pinyin

    syllables: list[str] = []
    for syllable in lazy_pinyin(text):
        syllable = syllable.lower()
        for old, new in _FUZZY_INITIALS:
            if syllable.startswith(old):
                syllable = new + syllable[len(old):]
                break
        syllables.append(syllable)
    return "".join(syllables)


def soundex(word: str) -> str:
    """标准 Soundex 的简化实现，用于英文同音词匹配。"""
    letters = re.sub(r"[^a-z]", "", word.lower())
    if not letters:
        return ""
    result = letters[0]
    previous = _SOUNDEX_CODES.get(letters[0], "")
    for char in letters[1:]:
        code = _SOUNDEX_CODES.get(char, "")
        if code and code != previous:
            result += code
        if char not in {"h", "w"}:
            previous = code
    return (result + "000")[:4]


def edit_distance(left: str, right: str) -> int:
    """Levenshtein 距离，用于限制英文替换的激进程度。"""
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for i, left_char in enumerate(left, start=1):
        current = [i]
        for j, right_char in enumerate(right, start=1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (left_char != right_char),
                )
            )
        previous = current
    return previous[-1]
