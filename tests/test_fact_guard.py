from fact_guard import compare_facts, extract_facts

SOURCE = (
    'In 1989, Barack Obama moved to Chicago. Sales rose 12.5% to $1,000 there. '
    'Dr. Maria Lopez of Stanford University said "the numbers surprised every one of us" in March.'
)


def texts(facts):
    return {f["text"] for f in facts}


def test_finds_numbers_names_and_quotations():
    kinds = {(f.kind, f.text) for f in extract_facts(SOURCE)}
    assert ("number", "1989") in kinds and ("number", "12.5%") in kinds
    assert any(kind == "name" and "Obama" in text for kind, text in kinds)
    assert ("quote", "the numbers surprised every one of us") in kinds


def test_the_same_text_loses_nothing():
    result = compare_facts(SOURCE, SOURCE)
    assert result["total"] == result["kept"] > 5
    assert result["missing"] == result["added"] == []


def test_other_wording_of_the_same_fact_counts_as_kept():
    rewrite = ('Obama went to Chicago in 1989. There, sales went up 12.5 percent, to $1000. Lopez, from Stanford University: '
               '"The numbers surprised every one of us."')
    assert compare_facts(SOURCE, rewrite)["missing"] == []


def test_reports_what_was_lost_and_what_was_invented():
    result = compare_facts(SOURCE, "He moved to Chicago. Sales rose 40% there, says Peter Hansen.")
    assert {"1989", "12.5%"} <= texts(result["missing"])
    assert {"40%", "Peter Hansen"} <= texts(result["added"])
