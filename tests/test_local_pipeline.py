import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

import detection
import selector
from web_app.main import app
from web_app.services import local_pipeline

PARAGRAPH = "Общината откри нов парк до реката, който струва 5 млн. лева. " * 15
TEXT = f"{PARAGRAPH}\n\n{PARAGRAPH}"


@pytest.fixture(autouse=True)
def fast_detectors(monkeypatch):
    monkeypatch.setattr(detection, "raw_scores", lambda text: {"classifier": 0.0})


def _run(monkeypatch, rewrite):
    monkeypatch.setattr(local_pipeline, "rewrite_part", rewrite)

    async def collect():
        return [json.loads(line) async for line in local_pipeline.local_rewrite_generator(TEXT, TEXT, None, None, [])]
    return asyncio.run(collect())


def test_shows_every_part_and_cleans_what_the_model_leaves(monkeypatch):
    async def rewrite(client, part):
        return selector.examine(part, "**Паркът** до реката струва 5 млн. лева.", {"classifier": 0.0})

    events = _run(monkeypatch, rewrite)
    assert [e["data"]["number"] for e in events if e["type"] == "part"] == [1, 2]
    done = events[-1]["data"]
    assert done["rewritten_text"] == "\n\n".join(["Паркът до реката струва 5 млн. лева."] * 2)
    assert "".join(e["data"] for e in events if e["type"] == "chunk") == done["rewritten_text"]
    assert done["facts"]["missing"] == [] and set(done["detectors"]) == {"before", "after", "limit"}


def test_a_model_that_does_not_answer_is_an_error_and_not_a_text(monkeypatch):
    async def rewrite(client, part):
        raise httpx.ConnectError("refused")

    events = _run(monkeypatch, rewrite)
    assert events[-1]["type"] == "error" and not any(e["type"] == "done" for e in events)


def test_the_page_offers_this_computer_only_when_a_model_is_set_up(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    assert client.get("/api/engines").json()["local"] is False
    assert client.post("/api/process", data={"action": "rewrite", "text": "Текст", "engine": "local"}).status_code == 400
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:1/v1")
    assert client.get("/api/engines").json()["local"] is True
