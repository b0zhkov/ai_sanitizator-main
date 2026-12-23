import asyncio
from types import SimpleNamespace

import pytest

import rewriting_agent as module


class FakeChain:
    """Plays one scripted answer per attempt; an exception in the script is raised."""

    def __init__(self, *attempts):
        self.attempts = list(attempts)
        self.calls = 0

    async def astream(self, inputs):
        self.inputs = inputs
        script = self.attempts[self.calls]
        self.calls += 1
        for item in script:
            if isinstance(item, Exception):
                raise item
            yield SimpleNamespace(content=item)


def run(chain, monkeypatch, text="text", facts="free"):
    monkeypatch.setattr(module, "RETRY_DELAY_SECONDS", 0)
    agent = module.RewritingAgent.__new__(module.RewritingAgent)
    agent.chains = {facts: chain}
    received = []

    async def collect():
        async for chunk in agent.stream_rewrite(text, {}, facts):
            received.append(chunk)

    error = None
    try:
        asyncio.run(collect())
    except module.RewriteError as e:
        error = e
    return "".join(received), error


LONG = "word " * 60


def test_returns_only_what_is_inside_the_tags(monkeypatch):
    chain = FakeChain(["Sure! <final_", "text>", LONG, "end</final_text> bye"])
    assert run(chain, monkeypatch) == (LONG + "end", None)


def test_tries_again_when_nothing_was_shown(monkeypatch):
    chain = FakeChain([ConnectionError()], [], ["<final_text>ok</final_text>"])
    assert run(chain, monkeypatch) == ("ok", None)
    assert chain.calls == 3


def test_failure_is_an_error_and_never_text(monkeypatch):
    text, error = run(FakeChain(*[[ConnectionError()]] * 3), monkeypatch)
    assert text == "" and error is not None


def test_does_not_restart_after_text_was_shown(monkeypatch):
    chain = FakeChain(["<final_text>" + LONG, ConnectionError()])
    text, error = run(chain, monkeypatch)
    assert text and "incomplete" in str(error)
    assert chain.calls == 1


def test_short_answer_without_tags_is_kept(monkeypatch):
    assert run(FakeChain(["Short answer."]), monkeypatch) == ("Short answer.", None)


SOURCE = "Sales rose 12% in 1989."


def test_exact_mode_lists_the_facts_and_free_mode_does_not(monkeypatch):
    exact, free = FakeChain(["Up 12% in 1989."]), FakeChain(["ok"])
    run(exact, monkeypatch, SOURCE, "exact")
    run(free, monkeypatch, SOURCE, "free")
    assert exact.inputs["facts"] == "- 12%\n- 1989"
    assert "facts" not in free.inputs


def test_exact_mode_writes_again_until_nothing_is_missing(monkeypatch):
    chain = FakeChain(["Sales rose."], ["Sales rose 12% in 1989."], ["never asked for"])
    assert run(chain, monkeypatch, SOURCE, "exact") == ("Sales rose 12% in 1989.", None)
    assert chain.calls == 2


def test_exact_mode_returns_the_most_faithful_attempt(monkeypatch):
    chain = FakeChain(["Sales rose."], ["Sales rose in 1989."], [ConnectionError()])
    assert run(chain, monkeypatch, SOURCE, "exact") == ("Sales rose in 1989.", None)


def test_exact_mode_reports_failure(monkeypatch):
    text, error = run(FakeChain(*[[ConnectionError()]] * 3), monkeypatch, SOURCE, "exact")
    assert text == "" and error is not None
