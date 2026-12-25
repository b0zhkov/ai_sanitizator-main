"""
Checks what a rewrite did to the facts of the original text.

A detector score says nothing about whether the text still means the same. This file counts the
parts of a text that can be compared without judgement: numbers, names and direct quotations.
It reports the ones that disappeared and the ones that were not in the original at all, because
language models invent details as readily as they drop them.

It does not understand meaning: "sales rose 5%" and "sales fell 5%" look the same to it.
English names come from a small language model, which now and then takes an ordinary word for one.
There is no such model for Bulgarian in spaCy, but Bulgarian spelling helps: apart from the beginning of
a sentence, only names are written with a capital letter (not days, months, languages or nationalities).
"""
import re
from typing import NamedTuple

import _paths  # noqa: F401  centralised path setup
import shared_nlp
from language import detect_language


class Fact(NamedTuple):
    kind: str  # "number", "name" or "quote"
    text: str


_NUMBER = re.compile(
    r'(?<![\w.,])[$€£]?(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[.,:/-]\d+)*(?:st|nd|rd|th|s|г)?(?![\w])'
    r'(?:\s?%|\s(?:percent|per cent|hundred|thousand|million|billion|trillion'
    r'|процента?|на сто|хиляди|милион[а]?|милиарда?|млн|млрд)\b)?', re.IGNORECASE)
_QUOTE = re.compile(r'["\u201c\u201e]([^"\u201c\u201d\u201e\n]+)["\u201d\u201c]')
_NAME_LABELS = {"PERSON", "ORG", "GPE", "LOC", "FAC", "NORP", "PRODUCT", "EVENT", "WORK_OF_ART", "LAW"}
_MIN_QUOTE_WORDS = 4  # shorter ones are usually single terms in quotation marks
_CAPITALIZED = re.compile(r"\b[A-ZА-Я][\w'’]*(?:[ -][A-ZА-Я][\w'’]*)*")
_POLITE = {"ви", "вие", "вас", "вам", "ваш", "ваша", "ваше", "ваши", "вашият", "вашия", "вашата", "вашето", "вашите"}
# "the" is an ending in Bulgarian, and it can follow an ending for gender or number
_ENDINGS = (("ият", "ът", "ят", "та", "то", "те"), ("ия", "а", "я", "и", "о", "е"))
_TITLES = {"the", "a", "an", "mr", "mrs", "ms", "dr", "prof", "professor", "president", "sir", "of", "and", "for", "'s", "s"}


def _digits(number: str) -> str:
    """"$1,000", "1 000" and "1000" are the same number; "20 percent" and "20%" too, and "3,5" and "3.5"."""
    number = re.sub(r'(?<=\d)[ \u00a0](?=\d{3})', '', number)
    number = re.sub(r'(?<=\d),(?=\d{3})', '', re.match(r'\D*([\d.,:/-]*\d)', number).group(1))
    return number.replace(',', '.')


def _name_words(name: str) -> list[str]:
    return [w for w in re.findall(r"[^\W\d_]+", name.lower()) if w not in _TITLES]


def _stem(word: str) -> str:
    """"Министерството" and "министерство", "Античен" and "Античния" are the same name."""
    for endings in _ENDINGS:
        ending = next((e for e in endings if word.endswith(e) and len(word) - len(e) >= 3), "")
        word = word.removesuffix(ending)
    return re.sub(r"(?<=[^аеиоуъюя])ен$", "н", word)


def _bulgarian_names(text: str):
    # a headline in capital letters says nothing about names
    text = re.sub(r"(?m)^[^a-zа-я\n]{12,}$", lambda line: line.group().lower(), text)
    inside, first = [], []
    for match in _CAPITALIZED.finditer(text):
        before = text[:match.start()].rstrip(" ")
        opens_quote = before[-1:] in {'"', '„', '“', '('}
        closing = re.match(r'[^"“”)]*', text[match.end():]).group()
        short_title = opens_quote and len((match.group() + closing).split()) <= 3 and not re.search(r"[.!?,]$", closing)
        starts_sentence = not before or before[-1] in ".!?…:\n-" or opens_quote and not short_title
        # "Според Министерството": the first word says nothing, the second one is a name
        name = match.group().split(" ", 1)[-1] if starts_sentence else match.group()
        (first if starts_sentence and name == match.group() else inside).append(name)
    known = {_stem(word) for name in inside for word in _name_words(name)}
    # one capitalized word at the start of a sentence is a name only if it is one elsewhere, or an abbreviation
    yield from inside
    yield from (word for word in first if _stem(word.lower()) in known or len(word) > 1 and word.isupper())


def _english_names(text: str):
    for entity in shared_nlp.get_nlp_full()(text).ents:
        name = re.sub(r"^(?:the|a|an)\s+|['\u2019]s?$", '', entity.text, flags=re.IGNORECASE)
        # any word is capitalized at the start of a sentence; a name never appears in lowercase
        only_a_capital = entity[0].is_sent_start and re.search(rf"\b{re.escape(name.lower())}\b", text)
        if entity.label_ in _NAME_LABELS and name[:1].isupper() and not only_a_capital:
            yield name


def _plain(text: str) -> str:
    return ' '.join(re.findall(r"\w+", text.lower()))


def extract_facts(text: str) -> list[Fact]:
    facts, seen = [], set()

    def add(kind, fragment, key):
        if key and (kind, key) not in seen:
            seen.add((kind, key))
            facts.append(Fact(kind, fragment.strip()))

    for match in _NUMBER.finditer(text):
        add("number", match.group(), _digits(match.group()))
    for match in _QUOTE.finditer(text):
        if len(match.group(1).split()) >= _MIN_QUOTE_WORDS:
            add("quote", match.group(1), _plain(match.group(1)))
    bulgarian = detect_language(text) == "bg"
    for name in (_bulgarian_names if bulgarian else _english_names)(text):
        words = [w for w in _name_words(name) if w not in _POLITE]
        if words:
            # "Barack Obama" and a later "Obama" are one person
            add("name", name, _stem(words[-1]) if bulgarian else words[-1])
    return facts


def _is_present(fact: Fact, text: str, numbers: set[str], words: set[str]) -> bool:
    if fact.kind == "number":
        return _digits(fact.text) in numbers
    if fact.kind == "quote":
        return _plain(fact.text) in text
    name = _name_words(fact.text)[-1]
    return name in words or _stem(name) in words


def _lookup(text: str):
    words = set(re.findall(r"[^\W\d_]+", text.lower()))
    if detect_language(text) == "bg":
        words |= {_stem(word) for word in words}
    return _plain(text), {_digits(m.group()) for m in _NUMBER.finditer(text)}, words


def compare_facts(original: str, rewrite: str) -> dict:
    """Facts of the original that the rewrite lost, and facts it added on its own."""
    in_original, in_rewrite = _lookup(original), _lookup(rewrite)
    expected = extract_facts(original)
    missing = [f for f in expected if not _is_present(f, *in_rewrite)]
    added = [f for f in extract_facts(rewrite) if not _is_present(f, *in_original)]
    return {
        "total": len(expected),
        "kept": len(expected) - len(missing),
        "missing": [f._asdict() for f in missing],
        "added": [f._asdict() for f in added],
    }
