"""
HTML Cleaner module.

This module strips HTML tags from text while preserving the content.
Only real HTML elements count as tags. A general parser treats every "<" as the start of
one, so in ordinary text it silently deletes whatever follows ("if a<b then c" -> "if a").
"""
import html
import re

from markdown_stripper import CODE

_BLOCK = 'address|article|aside|blockquote|dl|fieldset|figure|footer|form|h[1-6]|header|main|nav|ol|p|pre|section|table|ul'
_LINE = 'br|caption|dd|div|dt|figcaption|hr|legend|li|option|title|tr'
_CELL = 'td|th'
_INLINE = ('a|abbr|audio|b|base|bdi|bdo|body|button|canvas|cite|code|col|colgroup|data|datalist|del|details|dfn|dialog|'
           'em|embed|font|head|html|i|iframe|img|input|ins|kbd|label|link|map|mark|meta|meter|noscript|object|optgroup|'
           'output|param|picture|progress|q|rp|rt|ruby|s|samp|select|slot|small|source|span|strike|strong|sub|summary|'
           'sup|svg|path|tbody|template|textarea|tfoot|thead|time|track|tt|u|var|video|wbr|center')
_BARE_ATTRIBUTES = 'allowfullscreen|async|autoplay|checked|controls|defer|disabled|hidden|loop|multiple|muted|open|readonly|required|selected'

# name="value" pairs or known bare attributes, so "a <b and c> d" is not mistaken for a tag
_ATTRIBUTES = (r'(?:\s+(?:[\w:@.-]+\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s"\'<>=`]+)'
               rf'|(?:{_BARE_ATTRIBUTES})(?=[\s/>])))*\s*/?')


def _tag(names, closing_only=False):
    return re.compile(rf'<{"/" if closing_only else "/?"}(?:{names}){_ATTRIBUTES}>', re.IGNORECASE)


_DROPPED = re.compile(r'<!--.*?-->|<!doctype[^>]*>|<(script|style)\b[^>]*>.*?</\1\s*>', re.IGNORECASE | re.DOTALL)
_REPLACEMENTS = [
    (_tag(_BLOCK, closing_only=True), '\n\n'),
    (_tag(_BLOCK), ''),
    (re.compile(rf'</(?:{_LINE})\s*>|<(?:br|hr){_ATTRIBUTES}>', re.IGNORECASE), '\n'),
    (_tag(_LINE), ''),
    (_tag(_CELL, closing_only=True), ' '),
    (_tag(_CELL), ''),
    (_tag(_INLINE), ''),
]
_ENTITY = re.compile(r'&(?:#\d+|#x[0-9a-f]+|[a-z][a-z0-9]*);', re.IGNORECASE)


def _clean_part(text: str) -> str:
    text = _DROPPED.sub('', text)
    for pattern, replacement in _REPLACEMENTS:
        text = pattern.sub(replacement, text)
    return _ENTITY.sub(lambda m: html.unescape(m.group()), text)


def clean_html(text: str) -> str:
    if not text:
        return ""

    # code samples keep their tags; the Markdown step unwraps them afterwards
    parts, position = [], 0
    for code in CODE.finditer(text):
        parts += [_clean_part(text[position:code.start()]), code.group()]
        position = code.end()
    parts.append(_clean_part(text[position:]))
    return ''.join(parts)
