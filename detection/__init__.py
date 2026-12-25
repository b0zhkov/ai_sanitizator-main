"""
Two detectors, for Bulgarian and English, that look at different things:

- "classifier" (ngrams.py) knows the style of machine texts from examples,
- "curvature" (reader.py) asks a small language model whether the words are suspiciously likely.

Both run on the user's computer. The second one needs a model file, about 640 MB. Without it
the first one still works. How well they do is measured in evaluation/detectors.py.

    >>> detection.measure("Some text of at least a hundred words ...")
    {"classifier": 0.97, "curvature": 0.88, "both": 0.925}

A score is the share of human texts that look less like a machine's. 0.97 means that only 3 in 100 human texts
of the same language look more suspicious. It is not the probability that a machine wrote the text.
"""
import bisect
import json
import os
import threading
from functools import lru_cache
from pathlib import Path

from detection import ngrams
from language import detect_language

CALIBRATION = Path(__file__).with_name("calibration.json")
SUSPICIOUS = 0.95  # 5% of the human texts are above it, as in the RAID benchmark
MODEL = Path(os.getenv("DETECTOR_MODEL") or Path(__file__).resolve().parent.parent / "models" / "Qwen3-0.6B-Q8_0.gguf")


@lru_cache(None)
def _human_scores() -> dict:
    """Detector -> language -> number of words -> scores of human texts in even steps. Written by "evaluation/detectors.py calibrate"."""
    return json.loads(CALIBRATION.read_text())


@lru_cache(None)
def _reader():
    """The language model, loaded once. None if the file or the library is missing."""
    if not MODEL.exists():
        return None
    try:
        from detection.reader import Reader
        return Reader(MODEL)
    except ImportError:
        return None


_one_at_a_time = threading.Lock()  # the model has a single memory for what it reads


def raw_scores(text: str) -> dict[str, float]:
    """The detectors' own numbers. They only make sense in comparison, for example between two versions of a text."""
    scores = {"classifier": ngrams.score(text, detect_language(text))}
    if _reader() and len(text.split()) > 1:
        from detection.reader import curvature
        with _one_at_a_time:
            scores["curvature"] = curvature(_reader().read(text))
    return scores


def measure(text: str) -> dict[str, float]:
    words, language, shares = len(text.split()), detect_language(text), {}
    for name, score in raw_scores(text).items():
        by_length = _human_scores()[name][language]
        # a short text is compared with short texts, because their scores vary more
        human = by_length[max((n for n in by_length if int(n) <= words), key=int, default=min(by_length, key=int))]
        shares[name] = bisect.bisect_left(human, score) / len(human)
    return {**shares, "both": sum(shares.values()) / len(shares)}
