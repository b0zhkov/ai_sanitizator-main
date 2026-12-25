"""
A trained classifier for Bulgarian and English, based on pieces of words.

It counts sequences of 2 to 4 characters, including the edges of words, and adds up a learned weight for
each. Endings, function words and punctuation habits all leave a trace there, which suits a language with
as many word forms as Bulgarian. It reads a text in a few milliseconds and needs only the standard library.

What it knows are the habits of the texts in its training data (evaluation/train_ngrams.py), not "machine
writing" in general, so a low score is not proof that a person wrote the text.
"""
import gzip
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

WEIGHTS = Path(__file__).with_name("ngram_weights.json.gz")
SIZES = (2, 3, 4)


def ngrams(text: str):
    # Years give away when a text was written: the human texts are older than the models. Hence no digits.
    for word in re.sub(r"\d", "0", text.lower()).split():
        word = f" {word} "
        for size in SIZES:
            for start in range(len(word) - size + 1):
                yield word[start:start + size]


@lru_cache(None)
def _weights() -> dict:
    with gzip.open(WEIGHTS, "rt", encoding="utf-8") as file:
        return json.load(file)


def languages() -> list[str]:
    return list(_weights())


def score(text: str, language: str) -> float:
    """Above 0 the text is more like the machine texts of the training data, below 0 like the human ones."""
    model = _weights()[language]
    rarity, weight = model["rarity"], model["weight"]
    total = length = 0.0
    for ngram, count in Counter(ngrams(text)).items():
        if ngram in rarity:
            value = (1 + math.log(count)) * rarity[ngram]
            total += value * weight[ngram]
            length += value * value
    return total / math.sqrt(length) + model["bias"] if length else model["bias"]
