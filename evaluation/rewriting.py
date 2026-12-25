"""
Compares models and instructions for rewriting, on machine texts from detection_data.py.

    LLM_BASE_URL=http://127.0.0.1:8080/v1 python evaluation/rewriting.py write --texts texts.jsonl --name gemma4-e2b
    DETECTOR_MODEL=Qwen3-0.6B-Q8_0.gguf python evaluation/rewriting.py score
    python evaluation/rewriting.py report

"write" needs the server from text-rewriting/local_model.py. "score" is a separate step, because the detectors
and the server would fight for the processor and spoil the measured times. All steps continue where they stopped.
"""
import argparse
import asyncio
import collections
import json
import sys
import time
from pathlib import Path

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _paths  # noqa: E402,F401
import detection  # noqa: E402
import guided_rewriter  # noqa: E402
import local_model  # noqa: E402
from detection.reader import Reader, binoculars  # noqa: E402
from fact_guard import compare_facts  # noqa: E402
from output_cleaner import strip_commentary  # noqa: E402
from prompts import REWRITING_PROMPTS, SHORT_PROMPTS, STYLED_PROMPTS  # noqa: E402
from segmenter import MAX_WORDS, join_text, split_text  # noqa: E402
from selector import choose, copied_share, examine  # noqa: E402

KINDS = {"bg": ("news",), "en": ("arxiv", "reddit", "wikipedia")}


def load(path) -> list[dict]:
    path = Path(path)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def append(path, row):
    with open(path, "a", encoding="utf-8") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


def sources(texts, per_language: int, author: str, skip: int = 0):
    """The same texts for every model and instruction, so that the comparison is paired."""
    rows = [r for r in load(texts) if r["part"] == "test" and r["author"] == author]
    for language, kinds in KINDS.items():
        for kind in kinds:
            own = [r for r in rows if r["language"] == language and r["kind"] == kind]
            first = skip // len(kinds)
            yield from own[first:first - (-per_language // len(kinds))]


def human_samples(texts, number: int) -> dict:
    """Texts by people of every kind, from a part that is not tested. They stand for the user's own writing."""
    samples = {}
    for r in load(texts):
        own = samples.setdefault((r["language"], r["kind"]), [])
        if r["author"] == "human" and r["part"] == "threshold" and len(own) < number:
            own.append(r["text"])
    return samples


def instruction(source: dict, rules: str) -> str:
    if rules != "long":
        return {"short": SHORT_PROMPTS, "styled": STYLED_PROMPTS}[rules][source["language"]].format(text=source["text"], words=len(source["text"].split()))
    messages = REWRITING_PROMPTS["exact"].format_messages(text=source["text"], analysis="{}", facts="- (see the text)")
    return "\n\n".join(m.content for m in messages)


async def write(args):
    done = {(r["name"], r["rules"], r["id"], r["variant"]) for r in load(args.out)}
    limit, examples = asyncio.Semaphore(args.parallel), collections.defaultdict(list)
    # with a high temperature only words with at least a tenth of the best word's probability may be drawn
    sampling = {"temperature": args.temperature, **({"top_p": 1, "min_p": 0.1} if args.temperature > 1 else {})}

    async def one(client, source, variant):
        async with limit:
            start = time.time()
            if args.rules == "guided":
                parts = split_text(source["text"], args.part_words // 2, args.part_words)
                text = join_text([(await guided_rewriter.rewrite_part(
                    client, part, examples[source["language"], source["kind"]], attempts=1)).text for part in parts])
            else:
                text = strip_commentary(await local_model.ask(client, local_model.conversation(instruction(source, args.rules), examples[source["language"], source["kind"]]), **sampling))
            append(args.out, {"name": args.name, "rules": args.rules, "id": source["id"], "variant": variant,
                              "language": source["language"], "source": source["text"], "text": text,
                              "seconds": round(time.time() - start, 1)})

    start = time.time()
    async with httpx.AsyncClient() as client:
        todo = [(s, v) for s in sources(args.texts, args.number, args.author, args.skip) if s["language"] in args.languages for v in range(args.variants)
                if (args.name, args.rules, s["id"], v) not in done]
        for kind, samples in (human_samples(args.texts, args.examples) if args.examples else {}).items():
            if any(kind == (s["language"], s["kind"]) for s, _ in todo):
                examples[kind] = await asyncio.gather(*(guided_rewriter.style_example(client, s) for s in samples))
        start = time.time()
        await asyncio.gather(*(one(client, *task) for task in todo))
    print(args.name, args.rules, len(todo), "rewrites in", round(time.time() - start), "seconds")


def score(args):
    path = f"{args.out}.scores"
    known = {r["text"] for r in load(path)}
    wanted = dict.fromkeys(t for r in load(args.out) for t in (r["source"], r["text"]))
    start = time.time()
    for text in [t for t in wanted if t and t not in known]:
        if time.time() - start > args.minutes * 60:
            break
        append(path, {"text": text, "raw": detection.raw_scores(text), "shares": detection.measure(text)})
    print(len(wanted), "texts,", len(load(path)), "scored")


def report(args):
    scores, groups = {r["text"]: r["shares"] for r in load(f"{args.out}.scores")}, {}
    for r in load(args.out):
        groups.setdefault((r["language"], r["name"], r["rules"]), []).append(r)
    print("| Language | Model | Rules | Texts | Facts kept | Facts added | Length | Copied | Classifier | Curvature | Flagged |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for language in KINDS:
        rows = {r["source"] for key, group in groups.items() if key[0] == language for r in group}
        before = [scores[t] for t in rows if t in scores]
        if before:
            print(f"| {language} | (before) | | {len(before)} | | | | | " + _detectors(before) + " |")
        for (own, name, rules), group in sorted(groups.items()):
            good = [r for r in group if r["text"] in scores]
            if own != language or not good:
                continue
            facts = [compare_facts(r["source"], r["text"]) for r in good]
            kept = sum(f["kept"] for f in facts) / max(1, sum(f["total"] for f in facts))
            print(f"| {language} | {name} | {rules} | {len(good)} of {len(group)} | {kept:.0%} | "
                  f"{np.mean([len(f['added']) for f in facts]):.1f} | "
                  f"{np.mean([len(r['text'].split()) / len(r['source'].split()) for r in good]):.0%} | "
                  f"{np.mean([copied_share(r['source'], r['text']) for r in good]):.0%} | "
                  + _detectors([scores[r["text"]] for r in good]) + " |")


def ways(args):
    """Source text -> way of rewriting -> its result. "one" is what you get on average without choosing."""
    scores, result = {r["text"]: r["raw"] for r in load(f"{args.out}.scores")}, {}
    for r in load(args.out):
        if r["text"] in scores and r["name"] == args.name:
            own = result.setdefault((r["language"], r["source"]), {"before": [r["source"]], "one": []})
            own.setdefault("guided", [r["text"]]) if r["rules"] == "guided" else own["one"].append(r["text"])
    for (_, source), own in result.items():
        candidates = [examine(source, text, scores[text]) for text in own["one"]]
        if candidates:
            own["best of all"] = [(choose(candidates) or min(candidates, key=lambda c: c.damage)).text]
    return scores, result


def held_out(args):
    """Binoculars had no say in the choice, so it shows whether the effect is real or only fools our own detectors."""
    path, start = f"{args.out}.heldout", time.time()
    observer, performer = Reader(args.observer), Reader(args.performer)
    humans = [r for r in load(args.texts) if r["part"] == "threshold" and r["author"] == "human"]
    wanted = [(language, "human", r["text"]) for language, kinds in KINDS.items() for kind in kinds
              for r in [h for h in humans if h["language"] == language and h["kind"] == kind][:-(-args.humans // len(kinds))]]
    # the four versions differ little, so the first one stands for "one"
    wanted += [(language, way, texts[0]) for (language, _), own in ways(args)[1].items() for way, texts in own.items() if texts]
    known = {r["text"] for r in load(path)}
    for language, way, text in wanted:
        if text not in known and time.time() - start < args.minutes * 60:
            append(path, {"language": language, "human": way == "human", "text": text, "score": binoculars(observer, performer, text)})
            known.add(text)
    print(len({w[2] for w in wanted} - known), "texts left")


def compare(args):
    """One rewrite, the best of several whole ones and the guided one, always for the same source texts."""
    scores, result = ways(args)
    outside = {r["text"]: r for r in load(f"{args.out}.heldout")}
    human = json.loads(detection.CALIBRATION.read_text())
    print("| Language | Way | Facts kept | Added | Length | Copied | Classifier | Curvature | Flagged | Held out | Flagged |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for language in KINDS:
        rows = [(source, own) for (own_language, source), own in result.items() if own_language == language and len(own) == 4]
        limits = {d: human[d][language]["150"][190] for d in ("classifier", "curvature")}
        people = [r["score"] for r in outside.values() if r["human"] and r["language"] == language]
        print(f"| {language} | people, limit | | | | | {limits['classifier']:.2f} | {limits['curvature']:.2f} | 5% | "
              + (f"{np.quantile(people, 0.95):.3f} | 5% |" if people else "| |"))
        for way in ("before", "one", "best of all", "guided"):
            made = [[examine(source, text, scores[text]) for text in own[way]] for source, own in rows]
            flat = [c for texts in made for c in texts]
            total = sum(c.facts["total"] for c in flat)
            flagged = np.mean([any(c.scores[d] > limits[d] for d in limits) for c in flat])
            new = [outside[own[way][0]]["score"] for _, own in rows if own[way][0] in outside]
            print(f"| {language} | {way} | {sum(c.facts['kept'] for c in flat) / max(1, total):.0%} | "
                  f"{np.mean([len(c.facts['added']) for c in flat]):.1f} | {np.mean([c.length for c in flat]):.0%} | "
                  f"{np.mean([c.copied for c in flat]):.0%} | {np.mean([c.scores['classifier'] for c in flat]):.2f} | "
                  f"{np.mean([c.scores['curvature'] for c in flat]):.2f} | {flagged:.0%} | "
                  + (f"{np.mean(new):.3f} | {np.mean(np.array(new) > np.quantile(people, 0.95)):.0%} |" if new and people else "| |"))


def _detectors(rows) -> str:
    flagged = np.mean([r["classifier"] > detection.SUSPICIOUS or r.get("curvature", 0) > detection.SUSPICIOUS for r in rows])
    return " | ".join([f"{np.mean([r[d] for r in rows]):.2f}" for d in ("classifier", "curvature")] + [f"{flagged:.0%}"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["write", "score", "report", "held-out", "compare"])
    parser.add_argument("--texts", default="texts.jsonl")
    parser.add_argument("--out", default="rewriting.jsonl")
    parser.add_argument("--name", help="what to call the model in the tables")
    parser.add_argument("--rules", choices=["short", "styled", "long", "guided"], default="short")
    parser.add_argument("--author", default="gpt-3.5", help="who wrote the texts that are rewritten")
    parser.add_argument("--number", type=int, default=12, help="texts per language")
    parser.add_argument("--examples", type=int, default=0, help="how many texts by people to show as a model for the style")
    parser.add_argument("--skip", type=int, default=0, help="texts per language to leave out, to confirm a result on new ones")
    parser.add_argument("--part-words", type=int, default=MAX_WORDS, help="longest part that is rewritten at once, for guided")
    parser.add_argument("--languages", nargs="+", default=list(KINDS))
    parser.add_argument("--temperature", type=float, default=0.8)
    parser.add_argument("--variants", type=int, default=1)
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--minutes", type=float, default=9)
    parser.add_argument("--observer", help="GGUF file of Llama 3.2 1B, for held-out")
    parser.add_argument("--performer", help="GGUF file of Llama 3.2 3B, for held-out")
    parser.add_argument("--humans", type=int, default=30, help="texts by people that set the limit of the held-out detector")
    arguments = parser.parse_args()
    if arguments.action == "write":
        asyncio.run(write(arguments))
    else:
        {"score": score, "report": report, "held-out": held_out, "compare": compare}[arguments.action](arguments)
