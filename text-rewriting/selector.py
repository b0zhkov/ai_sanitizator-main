"""
Chooses between several rewrites of the same part of a text.

First the ones that say something else are dropped, then the rest are ranked. In the other order the
detectors would decide alone, and they do not notice when a rewrite has lost half of the facts.

The ranking is the average place in two lists:
- how much the detectors suspect the rewrite,
- how many five-word sequences it copied. A watermark lives in short sequences of words. Without its key
  nobody can measure it, but everybody can measure how much of what carries it is left.
"""
import re
from typing import NamedTuple

from fact_guard import compare_facts

MIN_LENGTH, MAX_LENGTH = 0.75, 1.3  # compared with the original, in words
COPIED_WORDS = 5


class Candidate(NamedTuple):
    text: str
    facts: dict       # from compare_facts()
    copied: float     # share of the five-word sequences that are also in the original
    length: float     # 1.0 is as long as the original
    scores: dict      # from detection.raw_scores(), higher looks more like a machine

    @property
    def is_faithful(self) -> bool:
        return not self.facts["missing"] and not self.facts["added"] and MIN_LENGTH <= self.length <= MAX_LENGTH

    @property
    def damage(self) -> int:
        """How many facts were lost or invented. A wrong length is worse than any of them."""
        return (len(self.facts["missing"]) + len(self.facts["added"])
                + (0 if MIN_LENGTH <= self.length <= MAX_LENGTH else 1000))


def _sequences(text: str) -> set[tuple]:
    words = re.findall(r"\w+", text.lower())
    return {tuple(words[i:i + COPIED_WORDS]) for i in range(len(words) - COPIED_WORDS + 1)}


def copied_share(original: str, rewrite: str) -> float:
    new = _sequences(rewrite)
    return len(new & _sequences(original)) / len(new) if new else 0.0


def examine(original: str, rewrite: str, scores: dict) -> Candidate:
    return Candidate(rewrite, compare_facts(original, rewrite), copied_share(original, rewrite),
                     len(rewrite.split()) / max(1, len(original.split())), scores)


def _places(values: list[float]) -> list[float]:
    """0 for the lowest value. Equal values share a place."""
    return [sum(other < value for other in values) + (values.count(value) - 1) / 2 for value in values]


def choose(candidates: list[Candidate]) -> Candidate | None:
    """The best faithful rewrite, or None if there is none."""
    faithful = [c for c in candidates if c.is_faithful]
    if not faithful:
        return None
    detectors = [_places([c.scores[name] for c in faithful]) for name in faithful[0].scores]
    suspicion = [sum(places) / len(places) for places in zip(*detectors)] if detectors else [0.0] * len(faithful)
    copied = _places([c.copied for c in faithful])
    # with equal places the one that copied less wins
    return min(zip(faithful, suspicion, copied), key=lambda c: (c[1] + c[2], c[0].copied))[0]
