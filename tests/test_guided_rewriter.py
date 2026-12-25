import asyncio

import httpx
import pytest

import detection
import guided_rewriter
import local_model

PART = "Общината откри нов парк до реката. Той струва 5 млн. лева и има място за 300 дървета."


class FakeModel:
    """Every step offers the scripted continuations as (text, finished)."""

    def __init__(self, *steps):
        self.steps, self.beginnings = list(steps), []

    async def go_on(self, client, messages, beginning, versions, max_tokens, **options):
        self.beginnings.append(beginning)
        return self.steps[len(self.beginnings) - 1]


def rewrite(monkeypatch, model, suspicious="zzz", attempts=1):
    monkeypatch.setattr(local_model, "go_on", model.go_on)
    monkeypatch.setattr(detection, "raw_scores", lambda text: {"classifier": float(text.count(suspicious))})
    return asyncio.run(guided_rewriter.rewrite_part(None, PART, attempts=attempts))


def test_keeps_the_least_suspicious_continuation_and_goes_on_from_it(monkeypatch):
    model = FakeModel([("Нов парк zzz край водата пола", False), ("Край водата вече има нов пар", False)],
                      [(" парк за 5 млн. лева с 300 дървета.", True), (" парк zzz за 5 млн. лева с 300 дървета.", True)])
    result = rewrite(monkeypatch, model)
    # the half-written word at the end of a step is dropped and written again
    assert model.beginnings == ["", "Край водата вече има нов"]
    assert result.text == "Край водата вече има нов парк за 5 млн. лева с 300 дървета."
    assert result.is_faithful


def test_an_invented_number_loses_to_a_suspicious_text(monkeypatch):
    model = FakeModel([("За 9 млн. лева има парк с 300 дървета край водата вече.", True),
                       ("За 5 млн. лева zzz има парк с 300 дървета край водата.", True)])
    assert "zzz" in rewrite(monkeypatch, model).text


def test_does_not_stop_halfway_if_it_can_go_on(monkeypatch):
    model = FakeModel([("Има парк.", True), ("Край водата вече има нов zzz парк ", False)],
                      [("за 5 млн. лева с 300 дървета.", True)])
    assert rewrite(monkeypatch, model).text == "Край водата вече има нов zzz парк за 5 млн. лева с 300 дървета." \
        or model.beginnings[1].endswith("парк")


def test_tries_again_when_a_fact_is_lost(monkeypatch):
    lost, good = "Край водата вече има нов парк за 5 млн. лева с дървета.", "Край водата вече има нов парк за 5 млн. лева с 300 дървета."
    assert rewrite(monkeypatch, FakeModel([(lost, True)], [(good, True)]), attempts=2).text == good
    assert rewrite(monkeypatch, FakeModel([(good, True)], []), attempts=2).text == good


@pytest.mark.parametrize("endless", ["дума дума дума "])
def test_an_endless_answer_is_stopped(monkeypatch, endless):
    model = FakeModel(*[[(endless, False)]] * 50)
    assert len(rewrite(monkeypatch, model).text.split()) < 2 * len(PART.split())


@pytest.mark.parametrize("new, part, foreign", [
    ("по-благa присъда", "Присъдата е тежка.", True),          # a Latin "a" inside a Bulgarian word
    ("обма늠 жертвите", "Той измами хората.", True),
    ("под नारा за здраве", "Кампания за здраве.", True),
    ("парк на Microsoft", "Паркът е голям.", False),
    ("the Ω point", "The point Ω is near.", False),
    ("a naïve idea", "An idea.", False),
])
def test_letters_of_a_foreign_alphabet(new, part, foreign):
    assert guided_rewriter._has_foreign_letters(new, part) is foreign


def test_a_foreign_letter_loses_even_if_the_detectors_like_it(monkeypatch):
    model = FakeModel([("Край водата има п늠арк за 5 млн. лева с 300 дървета.", True), ("Край водата zzz има парк за 5 млн. лева с 300 дървета.", True)])
    assert "zzz" in rewrite(monkeypatch, model).text


def test_every_language_can_have_its_own_model(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://one/v1/")
    monkeypatch.delenv("LLM_BASE_URL_BG", raising=False)
    assert local_model.base_url("bg") == local_model.base_url("en") == "http://one/v1"
    monkeypatch.setenv("LLM_BASE_URL_BG", "http://two/v1")
    assert (local_model.base_url("bg"), local_model.base_url("en")) == ("http://two/v1", "http://one/v1")


def test_the_language_of_the_request_chooses_the_model(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://one/v1")
    monkeypatch.setenv("LLM_BASE_URL_BG", "http://two/v1")
    asked = []

    def answer(request):
        asked.append(request.url.host)
        return httpx.Response(200, json={"choices": [{"message": {"content": "2024 г."}, "finish_reason": "stop"}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            await local_model.go_on(client, local_model.conversation("Пренапиши този текст."), "2024", 1, 5)
            await local_model.go_on(client, local_model.conversation("Rewrite this text."), "", 1, 5)

    asyncio.run(run())
    assert asked == ["two", "one"]
