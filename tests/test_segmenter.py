import re

from language import detect_language
from segmenter import MAX_WORDS, join_text, split_sentences, split_text


def _paragraph(words, name="дума"):
    sentence = " ".join([name.capitalize()] + [name] * 9) + "."
    return " ".join([sentence] * (words // 10))


def test_nothing_is_lost_or_moved():
    text = "\n\n".join([_paragraph(60), "Заглавие", _paragraph(200, "втора"), _paragraph(700, "трета"), _paragraph(20, "край")])
    parts = split_text(text)
    assert re.sub(r"\s+", " ", join_text(parts)) == re.sub(r"\s+", " ", text)
    assert all(len(p.split()) <= MAX_WORDS * 1.2 for p in parts)


def test_heading_stays_with_its_text():
    parts = split_text("\n\n".join([_paragraph(150), "Ново заглавие", _paragraph(240, "втора")]))
    assert parts[1].startswith("Ново заглавие\n\nВтора")


def test_short_paragraphs_are_joined():
    assert len(split_text("\n\n".join([_paragraph(30)] * 5))) == 1


def test_long_paragraph_is_cut_into_similar_pieces():
    sizes = [len(p.split()) for p in split_text(_paragraph(600))]
    assert len(sizes) == 3 and max(sizes) - min(sizes) <= 10


def test_a_text_without_sentences_does_not_break_it():
    assert split_text("") == []
    assert join_text(split_text("дума " * 600)) == ("дума " * 600).strip()


def test_abbreviations_do_not_end_a_sentence():
    assert split_sentences("През 2017 г. Иван Петров замина. После се върна.") == ["През 2017 г. Иван Петров замина.", "После се върна."]
    assert split_sentences('"Не знам." Тя си тръгна.') == ['"Не знам."', "Тя си тръгна."]


def test_language():
    assert detect_language("Това е текст за Microsoft Word") == "bg"
    assert detect_language("A text about the city of Пловдив") == "en"
