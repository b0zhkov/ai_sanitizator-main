from selector import Candidate, choose, copied_share, examine

FACTS = {"total": 2, "kept": 2, "missing": [], "added": []}


def _candidate(name, copied=0.1, length=1.0, classifier=0.0, curvature=0.0, facts=FACTS):
    return Candidate(name, facts, copied, length, {"classifier": classifier, "curvature": curvature})


def test_copied_share_ignores_punctuation_and_case():
    original = "Градът построи нов парк до реката през пролетта."
    assert copied_share(original, original.upper().replace(".", "!")) == 1
    assert copied_share(original, "През пролетта до реката беше построен нов парк.") == 0
    assert copied_share(original, "") == 0


def test_a_changed_fact_loses_even_with_the_best_scores():
    changed = _candidate("changed", copied=0, classifier=-9, curvature=-9, facts={**FACTS, "added": [{"kind": "number", "text": "7"}]})
    lost = _candidate("lost", copied=0, classifier=-9, curvature=-9, facts={**FACTS, "missing": [{"kind": "number", "text": "7"}]})
    short = _candidate("short", copied=0, length=0.4, classifier=-9, curvature=-9)
    assert choose([changed, lost, short, _candidate("faithful")]).text == "faithful"
    assert choose([changed, lost, short]) is None
    assert min([lost, short], key=lambda c: c.damage).text == "lost"


def test_ranking_uses_the_detectors_and_the_copied_sequences():
    good, copies, suspicious = _candidate("good", 0.05, 1, -2, 1), _candidate("copies", 0.4, 1, -1, 2), _candidate("suspicious", 0.06, 1, 3, 4)
    assert choose([suspicious, copies, good]).text == "good"
    # one detector alone does not decide: "a" wins two of the three lists
    assert choose([_candidate("a", 0.1, 1, -1, 5), _candidate("b", 0.2, 1, 1, 4)]).text == "a"


def test_works_without_the_language_model():
    candidates = [c._replace(scores={"classifier": s}) for c, s in ((_candidate("a"), 2), (_candidate("b"), 1))]
    assert choose(candidates).text == "b"


def test_examine():
    candidate = examine("Парк за 5 млн. лева.", "Паркът струва 5 млн. лева.", {})
    assert candidate.is_faithful and candidate.length == 1 and candidate.damage == 0
    assert examine("Парк за 5 млн. лева.", "Паркът струва 6 млн. лева.", {}).damage == 2
