from fact_guard import compare_facts, extract_facts, restore_quotes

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


def test_numbers_written_as_words_are_the_same_numbers():
    assert compare_facts("Осъдиха го на 4 години затвор и 100 часа труд.", "Получи четири години затвор и сто часа труд.")["missing"] == []
    assert compare_facts("Двама ученици спечелиха пет медала.", "Учениците са 2, а медалите 5.")["added"] == []
    assert compare_facts("They won 7 medals.", "Seven medals were won.")["missing"] == []
    # "one" is no proof that the 1 is still there
    assert texts(compare_facts("Отборът вкара 1 гол.", "Един от играчите вкара.")["missing"]) == {"1"}


def test_a_country_and_its_adjective_are_the_same_name():
    report = compare_facts("Те живеят в България и работят в Шотландия.", "Живеят в български град, а шотландска фирма им плаща.")
    assert report["missing"] == [] and report["added"] == []
    assert texts(compare_facts("Те живеят в България.", "Те живеят в Белгия.")["added"]) == {"Белгия"}


def test_an_abbreviated_first_word_is_not_a_name():
    assert [f.text for f in extract_facts("Той отиде в Ст. Загора и говори за ЕС.")] == ["Загора", "ЕС"]
    assert [f.text for f in extract_facts("Отиде при И. Петров. Да. Това е така.")] == ["Петров"]


def test_changed_quotations_get_their_words_back():
    original = 'Радев каза, че "в еврозоната влагат по-лесно инвеститорите и е по-привлекателно за тях".'
    rewrite = 'Според Радев „еврозоната е по-привлекателна за инвеститорите“, а това е важно.'
    restored = restore_quotes(original, rewrite)
    assert restored == 'Според Радев „в еврозоната влагат по-лесно инвеститорите и е по-привлекателно за тях“, а това е важно.'
    assert compare_facts(original, restored)["missing"] == compare_facts(original, restored)["added"] == []


def test_the_ending_of_a_restored_quotation_fits_the_new_sentence():
    original = 'He said: "We will open the bridge in May." She asked: "Who is really on the team?"'
    rewrite = '"We are going to open the bridge in May," he said. "Who really is on this team," she asked.'
    assert restore_quotes(original, rewrite) == '"We will open the bridge in May," he said. "Who is really on the team?" she asked.'


def test_other_quotations_are_left_alone():
    original = 'Тя каза: "Няма да затворим завода тази година." Той добави: "Хората ще получат заплатите си."'
    # an exact one, an invented one, a term
    rewrite = '"Няма да затворим завода тази година", каза тя. "Времето утре ще бъде слънчево и топло", рече той за "новия план".'
    assert restore_quotes(original, rewrite) == rewrite
    assert len(compare_facts(original, rewrite)["added"]) == 1
