"""
Finds letters borrowed from another alphabet because they look the same.

A Cyrillic "а" inside an English word is invisible to the reader but gives a detector
a different token. SilverSpeak (Creo & Pudasaini 2025) brings seven detectors down to
chance level this way, and RAID (Dugan et al. 2024) shows large drops for most of the
detectors it tests. Such letters are both a trace of manipulation and a source of wrong
measurements, so they are returned to the alphabet of the word they stand in.

Only letters with a true lookalike are touched, and only when the rest of the word shows
which alphabet it belongs to. Bulgarian and Greek text is left as it is.
"""
import re

_LATIN_FOR = dict(zip(
    "асеіјорѕухһԁԛԝӏАВСЕНІЈКМОРЅТХУԚԜ",
    "aceijopsyxhdqwlABCEHIJKMOPSTXYQW",
))
_LATIN_FOR.update(zip("οΑΒΕΖΗΙΚΜΝΟΡΤΥΧ", "oABEZHIKMNOPTYX"))
_CYRILLIC_FOR = {latin: other for other, latin in _LATIN_FOR.items() if '\u0400' <= other <= '\u052F'}

_WORD = re.compile(r'[^\W\d_]+')
_LATIN = re.compile(r'[A-Za-z\u00C0-\u024F]')
_CYRILLIC = re.compile(r'[\u0400-\u052F]')
_GREEK = re.compile(r'[\u0370-\u03FF]')


def restore_lookalikes(text: str) -> tuple[str, int]:
    """Return the text with borrowed letters replaced and how many were replaced."""
    replaced = 0
    # a word made only of lookalikes ("а") can be judged only by the text around it
    foreign = [c for c in text if _CYRILLIC.match(c) or _GREEK.match(c)]
    all_lookalikes = bool(foreign) and all(c in _LATIN_FOR for c in foreign) and bool(_LATIN.search(text))

    def fix(match):
        nonlocal replaced
        word = match.group()
        latin = len(_LATIN.findall(word))
        borrowed = [c for c in word if _CYRILLIC.match(c) or _GREEK.match(c)]
        if not borrowed:
            return word

        if latin == 0:
            table = _LATIN_FOR if all_lookalikes else None
        elif all(c in _LATIN_FOR for c in borrowed):
            # "PDFа": a Latin abbreviation with a Bulgarian ending is ordinary spelling
            stem = word.rstrip(''.join(borrowed))
            if stem.isupper() and len(stem) > 1 and word[len(stem):].islower() and _LATIN.fullmatch(stem[-1]) \
                    and not any(c in borrowed for c in stem):
                return word
            table = _LATIN_FOR
        elif all(c in _CYRILLIC_FOR for c in word if _LATIN.match(c)) and len(borrowed) > latin:
            table = _CYRILLIC_FOR
        else:
            table = None

        if table is None:
            return word
        fixed = ''.join(table.get(c, c) for c in word)
        replaced += sum(a != b for a, b in zip(word, fixed))
        return fixed

    return _WORD.sub(fix, text), replaced
