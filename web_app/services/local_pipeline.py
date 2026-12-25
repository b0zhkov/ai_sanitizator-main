"""
The rewrite that runs on the user's own computer: part by part, in Bulgarian or English.

The cloud pipeline (rewrite_pipeline.py) writes the whole text at once with a large model and shows it word by word.
A small model on a processor needs minutes, so here every finished part is shown right away, with what the
detectors and the fact check say about it.
"""
import asyncio
import json
import time

import httpx

import _paths  # noqa: F401  centralised path setup
import detection
from fact_guard import compare_facts
from guided_rewriter import rewrite_part
from segmenter import join_text, split_text
from selector import copied_share
from text_sanitization.changes_log import build_changes_log
from web_app.routes_history import save_history_entry


def _event(kind: str, data) -> str:
    return json.dumps({"type": kind, "data": data}, ensure_ascii=False) + "\n"


def _rounded(scores: dict) -> dict:
    return {name: round(score, 2) for name, score in scores.items()}


async def local_rewrite_generator(raw_text: str, clean_text: str, db, user, changes: list):
    started = time.time()
    yield _event("stage", {"step": "clean", "clean_text": clean_text})
    before = await asyncio.to_thread(detection.measure, clean_text)
    yield _event("stage", {"step": "analyzed"})

    parts, texts, reports = split_text(clean_text), [], []
    try:
        async with httpx.AsyncClient() as client:
            for number, part in enumerate(parts, start=1):
                best = await rewrite_part(client, part)
                # the model can leave traces of its own, such as Markdown
                text, _ = await asyncio.to_thread(build_changes_log, best.text)
                facts = await asyncio.to_thread(compare_facts, part, text)
                texts.append(text)
                reports.append({
                    "number": number, "of": len(parts), "words": len(text.split()),
                    "before": _rounded(await asyncio.to_thread(detection.measure, part)),
                    "after": _rounded(await asyncio.to_thread(detection.measure, text)),
                    "copied": round(copied_share(part, text), 2),
                    "missing": facts["missing"], "added": facts["added"],
                })
                yield _event("chunk", ("\n\n" if number > 1 else "") + text)
                yield _event("part", reports[-1])
    except httpx.HTTPError as e:
        print(f"Local model error: {e!r}")
        yield _event("error", "The language model on this computer does not answer. Check that it is running and try again.")
        return

    yield _event("stage", {"step": "verifying"})
    rewritten = join_text(texts)
    after = await asyncio.to_thread(detection.measure, rewritten)
    facts = await asyncio.to_thread(compare_facts, clean_text, rewritten)
    if user:
        save_history_entry(db, user.id, "rewrite", raw_text, rewritten)
    yield _event("done", {
        "clean_text": clean_text, "rewritten_text": rewritten, "facts": facts,
        "changes": [*changes, {"description": "Rewritten on this computer", "text_before": clean_text, "text_after": rewritten}],
        "detectors": {"before": _rounded(before), "after": _rounded(after), "limit": detection.SUSPICIOUS},
        "parts": reports, "seconds": round(time.time() - started),
    })
