"""
This file is the last step before presenting the rewritten text to the user.

How much it changes depends on the strength the user chose:
- light:      the text stays as the model wrote it
- medium:     full word pairs are contracted ("do not" -> "don't") where English allows it
- aggressive: also adds the occasional typo and "&", which leaves visible mistakes
"""
import re
import os
import csv
from typing import Dict
from imperfection_injector import inject_imperfections
import shared_utils

_DATA_DIR = os.path.dirname(os.path.abspath(__file__))
_contraction_pairs: Dict[str, str] = {}
_data_loaded = False

_contraction_pattern = None
_contraction_lookup = None


def _load_csv_data() -> None:
    global _contraction_pairs, _data_loaded

    if _data_loaded:
        return

    _contraction_pairs = _load_two_column_csv("contraction_pairs.csv")
    _data_loaded = True


def _load_two_column_csv(filename: str) -> Dict[str, str]:
    filepath = os.path.join(_DATA_DIR, filename)
    result: Dict[str, str] = {}

    with open(filepath, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            values = list(row.values())
            key = str(values[0]).strip()
            value = str(values[1]).strip()
            if key and value:
                result[key] = value

    return result


# "they have a car" keeps its verb, "they have seen" does not
_PARTICIPLE_NEXT = re.compile(
    r"\s+(?:(?:also|already|always|ever|just|long|never|now|only|rarely|recently|since|still)\s+)?"
    r"(?:been|become|begun|brought|built|come|done|felt|found|given|gone|got|grown|heard|held|kept|known|learnt|"
    r"left|lost|made|met|paid|put|read|run|said|seen|sent|set|shown|spent|spoken|taken|taught|thought|told|"
    r"understood|won|worked|written|(?!\w*eed\b)\w{2,}ed)\b", re.IGNORECASE)
_WORD_NEXT = re.compile(r"\s+\w")
_ONLY_NEXT = re.compile(r"\s+only\b", re.IGNORECASE)
# after these the verb is stressed: "I know what it is about", "better than it is"
_STRESSED_AFTER = re.compile(r"\b(?:as|how|than|what|whatever|where|wherever|who|whoever)\s+$", re.IGNORECASE)
_QUOTATION = re.compile(r'("[^"\n]*"|\u201c[^\u201d\n]*\u201d)')


def _allows_contraction(match, contraction: str) -> bool:
    text, start, end = match.string, match.start(), match.end()
    if match.group().isupper():
        return False
    if contraction.endswith("n't"):
        return not _ONLY_NEXT.match(text, end)
    if contraction == "let's":
        # "let us" is an invitation only at the start of a sentence
        opens_sentence = not text[:start].strip() or text[:start].rstrip()[-1] in '.!?:;'
        return opens_sentence and bool(_WORD_NEXT.match(text, end))
    if contraction.endswith("'ve"):
        return bool(_PARTICIPLE_NEXT.match(text, end))
    return bool(_WORD_NEXT.match(text, end)) and not _STRESSED_AFTER.search(text, max(0, start - 12), start)


def contract(text: str) -> str:
    """Contract word pairs where English allows it, leaving direct quotations word for word."""
    global _contraction_pattern, _contraction_lookup
    _load_csv_data()

    if _contraction_pattern is None:
        # build a case-insensitive lookup + one big regex sorted longest-first
        _contraction_lookup = {k.lower(): v for k, v in _contraction_pairs.items()}
        # "have not" is listed too, so "I have" must not claim the "have" in "I have not"
        keys = '|'.join(re.escape(k) for k in sorted(_contraction_lookup, key=len, reverse=True))
        _contraction_pattern = re.compile(rf"\b(?!\w+ (?:have|had|will|would) not\b)(?:{keys})\b", re.IGNORECASE)

    def replacer(match):
        contraction = _contraction_lookup[match.group().lower()]
        if not _allows_contraction(match, contraction):
            return match.group()
        # keep original capitalization ("Do not" → "Don't", not "don't")
        return shared_utils.preserve_case(match.group(), contraction)

    parts = _QUOTATION.split(text)
    # odd items are the quotations themselves
    return ''.join(p if i % 2 else _contraction_pattern.sub(replacer, p) for i, p in enumerate(parts))


def humanize(text: str, strength: str = "medium") -> str:

    if not text or not text.strip():
        return text

    if strength != "light":
        text = contract(text)
    if strength == "aggressive":
        text = inject_imperfections(text)
    
    return text
