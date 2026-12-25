"""
Cuts a long text into parts that are rewritten one by one, and puts them back together.

A part is one or more whole paragraphs with 120 to 250 words. Smaller ones would leave the model no room to
move ideas around, larger ones would hide a paragraph that was hardly changed. Only a paragraph that is
too long by itself is cut, after a sentence. Headings and lists stay with the text that follows them.
"""
import re

MIN_WORDS = 120
MAX_WORDS = 250
# not after "г." or "Dr.": a sentence starts with a capital letter, and its last word has at least three letters
_SENTENCE_END = re.compile(r"(?<=\w{3}[.!?…])[\"'”“)]?\s+(?=[\"'„“(]?[A-ZА-Я])")


def _words(text: str) -> int:
    return len(text.split())


def split_sentences(text: str) -> list[str]:
    sentences, start = [], 0
    for end in _SENTENCE_END.finditer(text):
        sentences.append(text[start:end.end()].strip())
        start = end.end()
    return [s for s in [*sentences, text[start:].strip()] if s]


def _split_long(paragraph: str, max_words: int) -> list[str]:
    total = _words(paragraph)
    if total <= max_words:
        return [paragraph]
    # pieces of equal size, so that no short remainder is left at the end
    size = total / -(-total // max_words)
    pieces, current, used = [], [], 0
    for sentence in split_sentences(paragraph):
        if current and used + _words(sentence) / 2 > size * (len(pieces) + 1):
            pieces.append(" ".join(current))
            current = []
        current.append(sentence)
        used += _words(sentence)
    return [*pieces, " ".join(current)]


def split_text(text: str, min_words: int = MIN_WORDS, max_words: int = MAX_WORDS) -> list[str]:
    """The parts in order. join_text() gives back the text, with single empty lines between the paragraphs."""
    blocks = [piece for paragraph in re.split(r"\n\s*\n", text.strip()) if paragraph.strip()
              for piece in _split_long(paragraph.strip(), max_words)]
    parts, current = [], []
    for block in blocks:
        size = _words("\n\n".join(current))
        if current and size >= min_words or current and size + _words(block) > max_words and not _is_heading(current[-1]):
            parts.append("\n\n".join(current))
            current = []
        current.append(block)
    if current:
        last = "\n\n".join(current)
        # a short ending joins the part before it
        if parts and _words(last) < min_words / 2 and _words(parts[-1]) + _words(last) <= max_words * 1.2:
            parts[-1] += "\n\n" + last
        else:
            parts.append(last)
    return parts


def _is_heading(block: str) -> bool:
    return _words(block) <= 15 and not re.search(r"[.!?:;…]$", block)


def join_text(parts: list[str]) -> str:
    return "\n\n".join(part.strip() for part in parts if part.strip())
