"""
The normalizator ensures consistency in punctuation usage across the text.

It achieves this by:
1. Listing the typographic characters and their plain keyboard versions.
2. Using regular expressions to efficiently substitute these characters in the text.

The end goal is to have text with uniform punctuation, reducing noise for subsequent processing steps.
"""
import re

# the end of a line or a quotation, as in: "Wait—" she said
_NOTHING_FOLLOWS = re.compile('\\n|$|[\u201d\u2019]|["\'](?:\\W|$)')


def _spaced_dash(match):
    """An em dash separates two parts of a sentence, so the hyphen that replaces it needs spaces."""
    text, start, end = match.string, match.start(), match.end()
    left = '' if start == 0 or text[start - 1] == '\n' else ' '
    right = '' if _NOTHING_FOLLOWS.match(text, end) else ' '
    return f'{left}-{right}'


# (name shown in the change log, pattern, replacement)
PATTERNS = [
    ("Replaced Em Dashes", re.compile(r'(?<![ \t])[ \t]*\u2014[ \t]*'), _spaced_dash),
    ("Replaced En Dashes", re.compile('\u2013'), '-'),
    ("Straightened Double Quotes", re.compile('[\u201c\u201d\u201e\u201f]'), '"'),
    ("Straightened Apostrophes", re.compile('[\u2018\u2019\u201a\u201b]'), "'"),
    ("Replaced Ellipsis Characters", re.compile('\u2026'), '...'),
    ("Replaced Fraction Slashes", re.compile('\u2044'), '/'),
]


def normalize_punctuation(text: str) -> str:
    if not text:
        return ""

    for _, pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return text.replace('\r\n', '\n').replace('\r', '\n')
