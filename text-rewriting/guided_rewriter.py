"""
Writes a new version of a part of a text a few words at a time, and lets the detectors choose how it goes on.

The model proposes several continuations, about 15 words each. The one that fits best is kept, and the model goes
on from there. The simpler way is to write several whole texts and keep the best, but whole texts by the same
model are all about equally suspicious. Many small choices add up, for the same amount of writing.

The idea comes from "Adversarial Paraphrasing" (Cheng et al., 2025, https://arxiv.org/abs/2506.07001). There the
detector chooses every single word, which takes a graphics card. Here a step is long enough for a processor.
"""
import asyncio
import re
import unicodedata

import httpx

import _paths  # noqa: F401  centralised path setup
import detection
import local_model
from fact_guard import restore_quotes
from language import detect_language
from output_cleaner import strip_commentary
from prompts import STYLED_PROMPTS
from segmenter import MAX_WORDS, MIN_WORDS, split_text
from selector import MAX_LENGTH, MIN_LENGTH, Candidate, choose, examine

VERSIONS = 4
STEP_TOKENS = 24
# Shortest and longest part in words. BgGPT leaves things out: with parts of about 185 words it kept 67% of the
# length, with parts of about 90 words and the wanted length in the prompt 77%. In English that was not needed.
PART_WORDS = {"bg": (55, 110), "en": (MIN_WORDS, MAX_WORDS)}


async def _one_version(client: httpx.AsyncClient, part: str, messages: list[dict], versions: int) -> str:
    text, words, finished = "", len(part.split()), False
    while not finished and len(text.split()) < words * MAX_LENGTH:
        answers = await local_model.go_on(client, messages, text, versions, STEP_TOKENS, temperature=1.0, min_p=0.05)
        answers = [(new, end) for new, end in answers if not _has_foreign_letters(new, part)] or answers
        # the last word may be only half written
        options = {text + (new if end else re.sub(r"\S*$", "", new).rstrip()): end for new, end in answers}
        # a model that stops too early has left something out
        if len(text.split()) < words * MIN_LENGTH:
            options = {t: end for t, end in options.items() if not end} or options
        options.pop(text, None)
        if not options:
            break
        text = await asyncio.to_thread(_best_step, part, list(options))
        finished = options[text]
    return text.strip()


def _alphabets(text: str) -> set[str]:
    return {unicodedata.name(letter, "?").split()[0] for letter in text if letter.isalpha()}


def _has_foreign_letters(new: str, part: str) -> bool:
    """
    Detectors find a letter of another alphabet very "human", but it is only a slip of the model.
    Latin letters in a Bulgarian text are fine, except in the middle of a Bulgarian word.
    """
    mixed = any(len(_alphabets(word)) > 1 and word not in part for word in re.findall(r"[^\W\d_]+", new))
    return mixed or not _alphabets(new) <= _alphabets(part) | {"LATIN"}


def _best_step(part: str, texts: list[str]) -> str:
    if len(texts) == 1:
        return texts[0]
    candidates = [examine(part, text, detection.raw_scores(text)) for text in texts]
    # what is missing may still come, but an invented number or name will not go away
    fewest = min(len(c.facts["added"]) for c in candidates)
    faithful = {"missing": [], "added": []}
    return choose([c._replace(facts=faithful, length=1.0) for c in candidates if len(c.facts["added"]) == fewest]).text


def parts_of(text: str) -> list[str]:
    return split_text(text, *PART_WORDS[detect_language(text)])


def request(text: str) -> str:
    return STYLED_PROMPTS[detect_language(text)].format(text=text, words=len(text.split()))


async def style_example(client: httpx.AsyncClient, sample: str) -> tuple[str, str]:
    """
    Turns a piece of the user's own writing into an example: a machine version of it, answered with the original.

    The idea is from Krishna et al., 2020 (https://arxiv.org/abs/2010.05700): a paraphrase loses the personal style,
    so a text and its paraphrase show how to put the style back. Just showing the sample to a small model fails:
    in our test it rewrote the Bulgarian sample instead of the text and kept 38% of the facts.
    """
    return request(strip_commentary(await local_model.ask(client, local_model.conversation(request(sample))))), sample


async def rewrite_part(client: httpx.AsyncClient, part: str, examples: list[tuple[str, str]] = (),
                       versions: int = VERSIONS, attempts: int = 2) -> Candidate:
    """The most faithful attempt. Another one is made only if a fact was lost or invented."""
    messages, best = local_model.conversation(request(part), examples), None
    for _ in range(attempts):
        text = restore_quotes(part, await _one_version(client, part, messages, versions))
        candidate = await asyncio.to_thread(lambda: examine(part, text, detection.raw_scores(text)))
        if best is None or candidate.damage < best.damage:
            best = candidate
        if best.is_faithful:
            break
    return best
