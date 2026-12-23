"""
Emoji Cleaner module.

This module removes emojis and decorative symbols from text.
It relies on the Unicode emoji properties instead of hand-written ranges: the old ranges
also covered the fraction slash, brackets used in mathematics and rare Chinese characters.
"""
import regex

_EMOJI = regex.compile(
    r'[\p{Extended_Pictographic}--[©®™‼⁉ℹ↔-↙↩↪]]'
    r'|[\u2600-\u2767\u2794-\u27BF]'           # symbols and dingbats, without numbered circles
    r'|[\U0001F1E6-\U0001F1FF\U0001F3FB-\U0001F3FF]'  # flag letters and skin tones
    r'|\u20E3',
    flags=regex.VERSION1,
)


def remove_emojis(text: str) -> str:
    if not text:
        return ""

    return _EMOJI.sub('', text)
