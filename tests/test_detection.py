"""No language model is needed here: the readings are made by hand, and the trained weights are in the repository."""
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.append(str(Path(__file__).resolve().parent.parent / "evaluation"))
import detection_data as data  # noqa: E402
from detection import ngrams  # noqa: E402
from detection.reader import Reading, binoculars, curvature, probabilities  # noqa: E402

HUMAN_BG = ("Кметът каза, че няма да подпише договора (поне засега). „Не съм видял сметките, а и никой не ми ги показа“, "
            "сопна се той пред журналисти. Жителите на селото обаче чакат ремонта на пътя от 11 години.")
MACHINE_BG = ("Проектът беше представен от кмета на общината, който подчерта, че това е важна стъпка към подобряване на "
              "качеството на живот на жителите. Той добави, че общината ще продължи да работи за развитието на "
              "инфраструктурата, като осигури необходимите средства и подкрепа.")


def _read(p_table, choices):
    """What a model with these probabilities would report about a text made of these choices."""
    p = np.array(p_table, dtype=float)
    log_p = np.log(p)
    actual = log_p[np.arange(len(p)), choices]
    expected = (p * log_p).sum(1)
    return Reading(actual, expected, (p * log_p ** 2).sum(1) - expected ** 2, (log_p > actual[:, None]).sum(1))


def test_curvature_is_high_for_likely_choices_and_zero_on_average():
    table = [[0.6, 0.3, 0.1]] * 200
    likely, unlikely = _read(table, [0] * 200), _read(table, [2] * 200)
    by_chance = _read(table, np.random.default_rng(0).choice(3, 200, p=table[0]))
    assert curvature(likely) > 0.5 > 0.2 > abs(curvature(by_chance))
    assert curvature(unlikely) < -0.5
    assert curvature(_read(table[:20], [0] * 20)) == pytest.approx(curvature(likely))  # length does not matter
    assert likely.rank.max() == 0 and unlikely.rank.min() == 2


def test_probabilities_add_up_to_one():
    p, log_p = probabilities(np.array([[1000.0, 1001.0], [-5.0, 3.0]]))
    assert p.sum(1) == pytest.approx([1, 1])
    assert np.exp(log_p) == pytest.approx(p)
    assert p[0, 1] / p[0, 0] == pytest.approx(np.e)


class _FixedReader:
    """Stands in for a language model that always sees the same probabilities."""
    max_tokens = 100

    def __init__(self, p):
        self.scores = np.log(np.array(p))

    def tokenize(self, text):
        return [int(c) for c in text]

    def logits(self, tokens):
        yield 0, np.tile(self.scores, (len(tokens), 1))


def test_binoculars_is_higher_for_likely_choices():
    observer, performer = _FixedReader([0.5, 0.3, 0.2]), _FixedReader([0.6, 0.3, 0.1])
    assert 0 > binoculars(observer, performer, "0000000000") > binoculars(observer, performer, "0222222222")


def test_classifier_tells_two_bulgarian_styles_apart():
    assert ngrams.score(MACHINE_BG, "bg") > 0 > ngrams.score(HUMAN_BG, "bg")
    assert set(ngrams.languages()) == {"bg", "en"}


def test_classifier_does_not_see_years():
    assert ngrams.score("През 2017 г. беше открит паметник.", "bg") == ngrams.score("През 2024 г. беше открит паметник.", "bg")


def test_classifier_survives_a_text_it_knows_nothing_about():
    assert ngrams.score("", "bg") == ngrams.score("日本語", "bg")


def test_data_has_the_same_format_for_everyone():
    human = "Дневният ред е ясен.Общината обяви търг."
    machine = "Търг в общината\n\nДневният ред е ясен.\n\nОбщината обяви търг."
    assert data.same_format(human, "Търг в общината") == data.same_format(machine, "Търг в общината")


def test_cut_ends_with_a_sentence():
    text = "Това е едно изречение от шест думи. " * 60
    assert data.cut(text).endswith("думи.")
    assert len(data.cut(text).split()) <= data.WORDS
    assert data.cut("Кратък текст.") == ""


def test_same_headline_never_lands_in_two_parts():
    ends = [end for _, _, end in data.PARTS]
    assert [start for _, start, _ in data.PARTS] == [0, *ends[:-1]]


@pytest.mark.parametrize("model_file", [False, True], ids=["without the model", "with the model"])
def test_measure_compares_with_human_texts(monkeypatch, model_file):
    import detection
    likely = _read([[0.6, 0.3, 0.1]] * 100, [0] * 100)
    monkeypatch.setattr(detection, "_reader", lambda: type("Fake", (), {"read": lambda self, text: likely})() if model_file else None)
    human, machine = detection.measure(HUMAN_BG * 4), detection.measure(MACHINE_BG * 4)
    assert set(human) == {"classifier", "both"} | ({"curvature"} if model_file else set())
    assert all(0 <= score <= 1 for score in [*human.values(), *machine.values()])
    assert human["classifier"] < 0.8 < detection.SUSPICIOUS < machine["classifier"]


def test_calibration_covers_every_detector_language_and_length():
    import detection
    for name in ("classifier", "curvature"):
        for language in ngrams.languages():
            table = detection._human_scores()[name][language]
            assert set(table) == {"50", "100", "150", "200"}
            assert all(steps == sorted(steps) and len(steps) == 201 for steps in table.values())
            # short texts vary more, so an ordinary score there is a suspicious one in a long text
            assert table["50"][190] > table["200"][190]
