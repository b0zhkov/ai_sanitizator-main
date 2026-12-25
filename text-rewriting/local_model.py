"""
Asks a language model that runs on the user's own computer.

    llama-server -m gemma-4-E2B-it-Q4_K_M.gguf --port 8080 -np 4 -c 12288 --swa-full --cache-ram 0
    LLM_BASE_URL=http://127.0.0.1:8080/v1

--swa-full lets the server remember what it has read. Without it every request starts from the beginning.
--cache-ram 0 stops it from also keeping old requests, which took almost 10 GB after half an hour.
A model that knows Bulgarian well can run next to it, at LLM_BASE_URL_BG. Without it one model does both languages.
LLM_MODEL is only needed for programs that serve more than one model.
"""
import os

import httpx

from language import detect_language

TIMEOUT_SECONDS = 900  # without a graphics card a long answer takes minutes


def base_url(language: str = "en") -> str | None:
    """None when the user has not set up a local model."""
    own = os.getenv("LLM_BASE_URL_BG") if language == "bg" else None
    return (own or os.getenv("LLM_BASE_URL") or "").rstrip("/") or None


async def _request(client: httpx.AsyncClient, messages: list[dict], max_tokens: int, **options) -> list[tuple[str, bool]]:
    """The answers, each with whether the model finished it."""
    # not the last message: it can be a beginning of a few words or numbers
    question = [message["content"] for message in messages if message["role"] == "user"][-1]
    response = await client.post(f"{base_url(detect_language(question))}/chat/completions", timeout=TIMEOUT_SECONDS, json={
        "model": os.getenv("LLM_MODEL", "local"), "messages": messages, "max_tokens": max_tokens,
        "temperature": 0.8, "top_p": 0.95, **options,
        # newer models think before they answer unless they are told not to
        "chat_template_kwargs": {"enable_thinking": False},
    })
    return [(choice["message"]["content"] or "", choice.get("finish_reason") != "length")
            for choice in response.raise_for_status().json()["choices"]]


def conversation(prompt: str, examples: list[tuple[str, str]] = ()) -> list[dict]:
    """`examples` are earlier requests with the answers we would have liked. The model imitates them."""
    turns = [(role, text) for request, answer in examples for role, text in (("user", request), ("assistant", answer))]
    return [{"role": role, "content": text} for role, text in [*turns, ("user", prompt)]]


async def ask(client: httpx.AsyncClient, messages: list[dict], max_tokens: int = 1200, **options) -> str:
    text, finished = (await _request(client, messages, max_tokens, **options))[0]
    # an answer that ran out of tokens has no end, so it is no answer
    return text.strip() if finished else ""


async def go_on(client: httpx.AsyncClient, messages: list[dict], beginning: str, versions: int, max_tokens: int, **options):
    """Several ways to go on with an answer that starts with `beginning`, as (the text after it, finished)."""
    if beginning:
        messages = [*messages, {"role": "assistant", "content": beginning}]
    answers = await _request(client, messages, max_tokens, n=versions, **options)
    # llama.cpp repeats the beginning in its answer
    return [(text.removeprefix(beginning), finished) for text, finished in answers]
