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


NEWS = ('Кметът на Пловдив Иван Тотев обяви на 24 април 2017 г., че ремонтът ще струва 12 500 лева. '
        'Според Министерството на културата парите стигат за 3,5 млн. плочки. "Няма да спираме работа през зимата", каза Тотев. '
        'БАН ще следи обекта "Античен театър". Мястото е затворено от вторник.')


def test_bulgarian_facts():
    facts = extract_facts(NEWS)
    assert [f.text for f in facts if f.kind == "number"] == ["24", "2017", "12 500", "3,5 млн"]
    assert [f.text for f in facts if f.kind == "name"] == ["Пловдив Иван Тотев", "Министерството", "Античен", "БАН"]
    assert [f.text for f in facts if f.kind == "quote"] == ["Няма да спираме работа през зимата"]


def test_bulgarian_rewrite_with_the_same_facts():
    rewrite = ('Ремонтът ще струва 12500 лв., съобщи Тотев на 24 април 2017г. "Няма да спираме работа през зимата", добави той. '
               'От министерството на културата смятат, че 3.5 млн. плочки са по силите им. За "Античния театър" ще отговаря БАН.')
    report = compare_facts(NEWS, rewrite)
    assert report["missing"] == [] and report["added"] == []


def test_bulgarian_rewrite_with_changed_facts():
    report = compare_facts(NEWS, "Кметът Петров каза, че ремонтът в Пловдив ще струва 13 500 лева. От БАН следят обекта.")
    assert {"24", "2017", "12 500", "3,5 млн", "Министерството"} <= {f["text"] for f in report["missing"]}
    assert [f["text"] for f in report["added"]] == ["13 500", "Петров"]


def test_polite_you_and_headlines_are_not_names():
    assert extract_facts("НОВО УЧИЛИЩЕ В КВАРТАЛА\nУважаеми читатели, благодарим Ви за вниманието. Очакваме Вашите писма.") == []
