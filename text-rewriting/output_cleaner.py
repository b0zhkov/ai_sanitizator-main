"""
Removes what the model says about the rewrite, leaving only the rewrite.

The prompt asks for the text inside <final_text> tags and for no comments, but smaller models often
ignore that: in our test with Llama 3.1 8B about half of the answers opened with "Here's a rewritten
version" and about half ended with a list of the changes. Such a sentence gives the text away
better than any statistic.

Only the first and the last paragraphs are examined, and only sentences that talk about the
rewriting itself are dropped, so a text that merely starts with "Here is" is left alone.
"""
import re

_WRAPPED = re.compile(r'<(\w*text)>(.*?)(?:</\1>|\Z)', re.DOTALL | re.IGNORECASE)
_TAG = re.compile(r'</?\w*text>', re.IGNORECASE)

_ABOUT_THE_REWRITE = (r'(?:re-?writ\w*|version|draft|hemingway|original (?:text|draft|narrative|length)|the text\b|new text'
                      r'|new piece|the rules?\b|guidelines|changes)')
_OPENING = re.compile(
    rf"\W*(?:(?:sure|okay|certainly|of course)\b[^\n]*|(?:here(?:['\u2019]s| is| are)|below is|this is|based on|after (?:re-?)?reading|i(?:['\u2019]ll| will|['\u2019]ve| have))\b[^\n]*{_ABOUT_THE_REWRITE}[^\n]*"
    r"|\*\*[^*\n]*(?:draft|re-?writ|version)[^*\n]*\*\*)",
    re.IGNORECASE)
_CLOSING = re.compile(
    rf"\W*(?:note\b|please note|i(?:['\u2019]ve| have| made| removed| kept| used| tried| avoided| followed| applied)\b|changes(?: made)?:|let me know"
    rf"|(?:this|the) (?:rewrite|rewritten|version|new|revised|final|fresh)\b)[^\n]*",
    re.IGNORECASE)


def strip_commentary(text: str) -> str:
    wrapped = _WRAPPED.search(text)
    if wrapped and wrapped.group(2).strip():
        text = wrapped.group(2)
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', _TAG.sub('', text)) if p.strip()]

    while len(paragraphs) > 1 and _OPENING.fullmatch(paragraphs[0]):
        paragraphs = paragraphs[1:]
    if paragraphs:
        # the comment can also share a paragraph with the text: "Here's the rewrite:\nThe river..."
        first, _, rest = paragraphs[0].partition('\n')
        if rest and first.rstrip().endswith(':') and _OPENING.fullmatch(first):
            paragraphs[0] = rest.strip()

    # everything after the first closing comment explains it; a comment can never be the whole text
    for i, paragraph in enumerate(paragraphs[1:], start=1):
        opens_a_list = paragraph.endswith(':') and paragraphs[i + 1:i + 2] and paragraphs[i + 1][0] in '*-'
        if _CLOSING.match(paragraph) and (opens_a_list or re.search(_ABOUT_THE_REWRITE, paragraph, re.IGNORECASE)):
            paragraphs = paragraphs[:i]
            break
    return '\n\n'.join(paragraphs)
