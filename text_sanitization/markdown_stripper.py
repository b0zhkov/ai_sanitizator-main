"""
Markdown Stripper module.

This module strips Markdown syntax from text: bold, italics, links, headers and code marks.
The rules follow CommonMark where it separates markup from ordinary characters, so
"2 * 3 * 4", "my_var_name" and "#hashtag" are not mistaken for formatting.
"""
import re

_FENCE = r'^[ ]{0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n(?P<block>.*?)(?:^[ ]{0,3}(?P=fence)[ \t]*$|\Z)'
# a closing mark right before a letter means old-style quotes ("`one' and `two'"), not code
_SPAN = r'(?<![`\\])(?P<ticks>`+)(?!`)(?P<span>[^\n]+?)(?<!`)(?P=ticks)(?![`\w])'
CODE = re.compile(rf'{_FENCE}|{_SPAN}', re.MULTILINE | re.DOTALL)

# emphasis can wrap onto the next line but never past the end of a paragraph
# and never starts or ends with its own mark, so a censored "****" stays whole
_INSIDE = r'(?=[^\s*_~])((?:[^\n]|\n(?!\s*\n))+?)(?<=[^\s*_~])'
_LINK_TARGET = r'\((?:[^()\s]|\([^()\s]*\))*(?:\s+"[^"\n]*")?\)'

_MARKDOWN_ELEMENTS = [
    (re.compile(r'^[ ]{0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$', re.MULTILINE), ''),
    (re.compile(r'^[ ]{0,3}#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$', re.MULTILINE), r'\1'),
    (re.compile(r'^[ ]{0,3}>(?:[ \t]+|$)', re.MULTILINE), ''),
    # every list keeps one kind of mark, so the structure is still readable
    (re.compile(r'^([ \t]*)[*+][ \t]+(?=\S)', re.MULTILINE), r'\1- '),
    (re.compile(rf'!\[([^\]\n]*)\]{_LINK_TARGET}'), r'\1'),
    (re.compile(rf'\[([^\]\n]+)\]{_LINK_TARGET}'), r'\1'),
    (re.compile(rf'(?<![\w\\*])\*\*\*{_INSIDE}\*\*\*(?!\*)'), r'\1'),
    (re.compile(rf'(?<![\w\\*])\*\*{_INSIDE}\*\*(?!\*)'), r'\1'),
    (re.compile(rf'(?<![\w\\*])\*{_INSIDE}\*(?![\w*])'), r'\1'),
    # "__init__" is a name far more often than it is bold text
    (re.compile(rf'(?<![\w\\])__(?![a-z0-9_]+__){_INSIDE}__(?!\w)'), r'\1'),
    (re.compile(rf'(?<![\w\\])_(?!_){_INSIDE}(?<!_)_(?!\w)'), r'\1'),
    (re.compile(rf'(?<![\w\\~])~~{_INSIDE}~~(?!~)'), r'\1'),
    (re.compile(r'\\([\\`*_{}\[\]()#+\-.!>~|])'), r'\1'),
]


def _strip_part(text: str) -> str:
    for pattern, replacement in _MARKDOWN_ELEMENTS:
        text = pattern.sub(replacement, text)
    return text


def strip_markdown(text: str) -> str:
    if not text:
        return ""

    # set code aside first: whatever is inside it is content, not markup
    samples = []

    def set_aside(match):
        block = match.group('block')
        samples.append(block.rstrip('\n') if block is not None else match.group('span').strip())
        return f'\uE000{len(samples) - 1}\uE001'

    text = _strip_part(CODE.sub(set_aside, text))
    return re.sub('\uE000(\\d+)\uE001', lambda m: samples[int(m.group(1))], text)
