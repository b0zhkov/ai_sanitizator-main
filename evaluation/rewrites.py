"""
Compares the two sets of rewriting rules ("free" and "exact") on detection and on facts.

    python evaluation/rewrites.py generate --data ghostbuster-data --out rewrites.jsonl
    python evaluation/rewrites.py score    --data ghostbuster-data --out rewrites.jsonl --models models
    python evaluation/rewrites.py report   --out rewrites.jsonl

"generate" calls the model of the app with the keys from .env: --texts x 2 rules x --samples requests.
The other two run locally. See ablation.py for --data, --models and the packages they need.
"""
import argparse
import json
import re
from pathlib import Path

import ablation  # also registers the module folders on sys.path
import fact_guard
import llm_validator
import post_humanizer
from output_cleaner import strip_commentary
from prompts import REWRITING_PROMPTS

MAX_WORDS = 220
MAX_ATTEMPTS = 3  # as in rewriting_agent.py
DETECTORS = ("GPT-2 perplexity", "Fast-DetectGPT", "RoBERTa")


def _shorten(text):
    """Whole sentences up to MAX_WORDS, so that every text costs about the same."""
    result = ''
    for sentence in re.findall(r'.+?(?:[.!?]["\')]?(?=\s)|$)\s*', text, flags=re.DOTALL):
        if len((result + sentence).split()) > MAX_WORDS:
            break
        result += sentence
    return result.strip()


def generate(args):
    from llm_info import get_llm
    texts = [_shorten(t) for author, t in ablation.sample_texts(args.data, max(1, args.texts // 6)) if author != "human"]
    with open(args.out, "a", encoding="utf-8") as out:
        for text in texts:
            inputs = {"text": text, "facts": "\n".join(f"- {f.text}" for f in fact_guard.extract_facts(text)) or "- (none)"}
            inputs["analysis"] = json.dumps({"statistical_metrics": llm_validator.collect_stats(text), "llm_critique": None}, indent=2)
            for rules, prompt in REWRITING_PROMPTS.items():
                chain = prompt | get_llm()
                answers = [chain.invoke(inputs).content for _ in range(args.samples)]
                out.write(json.dumps({"rules": rules, "source": text, "answers": answers}) + "\n")
                out.flush()
                print(rules, [len(a.split()) for a in answers])


def score(args):
    detectors = ablation.Detectors(args.models)

    def measure(text, source):
        facts = fact_guard.compare_facts(source, text)
        return {**detectors.score(text), "missing": len(facts["missing"]), "added": len(facts["added"]),
                "kept": facts["kept"] / facts["total"] if facts["total"] else None}

    rows = [json.loads(line) for line in Path(args.out).read_text(encoding="utf-8").splitlines()]
    humans = [_shorten(t) for author, t in ablation.sample_texts(args.data, 25) if author == "human"]
    result = {"human": [detectors.score(t) for t in humans], "texts": {}}
    for row in rows:
        entry = result["texts"].setdefault(row["source"], {"original": [measure(row["source"], row["source"])]})
        rewrites = (post_humanizer.contract(strip_commentary(a)) for a in row["answers"])
        entry[row["rules"]] = [measure(r, row["source"]) for r in rewrites if r.strip()]
    Path(args.out).with_suffix(".scores.json").write_text(json.dumps(result))


def _until_nothing_is_missing(samples):
    tried = []
    for sample in samples[:MAX_ATTEMPTS]:
        tried.append(sample)
        if not sample["missing"]:
            break
    return [min(tried, key=lambda s: (s["missing"], s["added"]))]


def report(args):
    import numpy as np
    data = json.loads(Path(args.out).with_suffix(".scores.json").read_text())
    # the detector may wrongly accuse 5% of the human texts
    limits = {d: np.quantile([h[d] for h in data["human"]], 0.95) for d in DETECTORS}
    texts = [t for t in data["texts"].values() if t.get("free") and t.get("exact")]
    rng = np.random.default_rng(0)

    choices = {
        "original": lambda t: t["original"],
        "free": lambda t: t["free"],
        "exact, prompt only": lambda t: t["exact"],
        "exact, with the fact check": lambda t: _until_nothing_is_missing(t["exact"]),
        "free, chosen by Fast-DetectGPT": lambda t: [min(t["free"], key=lambda s: s["Fast-DetectGPT"])],
        "exact, chosen by Fast-DetectGPT": lambda t: [min(t["exact"], key=lambda s: s["Fast-DetectGPT"])],
    }

    def per_text(choose, value):
        means = []
        for text in texts:
            values = [v for v in map(value, choose(text)) if v is not None]
            means.append(np.mean(values) if values else np.nan)
        return np.array(means)

    def against_free(choose, value):
        change = per_text(choose, value) - per_text(choices["free"], value)
        change = change[~np.isnan(change)]
        low, high = np.quantile(change[rng.integers(0, len(change), (4000, len(change)))].mean(1), [0.025, 0.975])
        return f"{change.mean():+.2f} ({low:+.2f} to {high:+.2f})"

    print(f"{len(texts)} texts, {len(data['human'])} human ones for the limits\n")
    print("| Rewrite | " + " | ".join(DETECTORS) + " | Facts kept |\n" + "|---" * 5 + "|")
    for name, choose in choices.items():
        detected = [f"{per_text(choose, lambda s, d=d: float(s[d] > limits[d])).mean():.0%}" for d in DETECTORS]
        print(f"| {name} | " + " | ".join(detected) + f" | {np.nanmean(per_text(choose, lambda s: s['kept'])):.0%} |")
    print('\nAverage score against "free", with a 95% interval (a lower detector score looks more human)\n')
    print("| Rewrite | " + " | ".join(DETECTORS) + " | Facts kept |\n" + "|---" * 5 + "|")
    for name, choose in choices.items():
        if name != "free":
            cells = [against_free(choose, lambda s, d=d: s[d]) for d in DETECTORS] + [against_free(choose, lambda s: s["kept"])]
            print(f"| {name} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("generate", "score", "report"))
    parser.add_argument("--data")
    parser.add_argument("--models")
    parser.add_argument("--out", required=True)
    parser.add_argument("--texts", type=int, default=12)
    parser.add_argument("--samples", type=int, default=4)
    arguments = parser.parse_args()
    {"generate": generate, "score": score, "report": report}[arguments.action](arguments)
