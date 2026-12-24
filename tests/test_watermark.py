"""The watermarks have to be found when they are there, and only then. No language model is needed."""
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.append(str(Path(__file__).resolve().parent.parent / "evaluation"))
import watermark as wm  # noqa: E402


def _write(scheme, length=400, seed=0):
    """Random logits play the language model."""
    rng, tokens, seen = np.random.default_rng(seed), [], set()
    for _ in range(length):
        tokens.append(wm.choose(rng.normal(0, 2, 500), tokens, scheme, seen, rng))
    return tokens


@pytest.mark.parametrize("make", wm.SCHEMES.values(), ids=wm.SCHEMES)
def test_watermark_is_found_only_with_its_key(make):
    marked = _write(make())
    assert wm.z_score(marked, make()) > 6
    assert abs(wm.z_score(marked, make(key=77))) < 4
    assert abs(wm.z_score(_write(None), make())) < 4


@pytest.mark.parametrize("make", wm.SCHEMES.values(), ids=wm.SCHEMES)
def test_changed_tokens_weaken_the_watermark(make):
    marked = _write(make())
    edited = [t if i % 3 else (t + 1) % 500 for i, t in enumerate(marked)]
    assert wm.z_score(edited, make()) < 0.7 * wm.z_score(marked, make())


def test_synthid_does_not_change_the_probabilities_on_average():
    p = np.array([0.5, 0.3, 0.2])
    average = np.mean([wm.SynthID().probabilities((i, 1, 2, 3), np.arange(3), p) for i in range(1500)], axis=0)
    assert average == pytest.approx(p, abs=0.05)


def test_too_short_text_has_no_score():
    assert wm.z_score([1, 2], wm.SynthID()) == 0.0
