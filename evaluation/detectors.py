"""
Measures how well the detectors tell human texts from machine texts, and how often they accuse a person.

    python evaluation/detectors.py score  --texts texts.jsonl --model Qwen3-0.6B-Q8_0.gguf --out readings.pkl
    python evaluation/detectors.py report --texts texts.jsonl --out readings.pkl
    python evaluation/detectors.py calibrate --texts texts.jsonl --out readings.pkl

"score" is the slow part, about 2 seconds for a Bulgarian text and 1 for an English one on 4 cores. It can be
stopped at any time and continues where it was. "calibrate" writes detection/calibration.json. Needs scikit-learn.
"""
import argparse
import json
import pickle
import random
import sys
import time
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from detection import ngrams  # noqa: E402
from detection.reader import Reader, Reading, curvature  # noqa: E402

ALLOWED_FALSE_ALARMS = 0.05  # as in RAID
LENGTHS = (50, 100, 150, 200)  # words
CALIBRATION = Path(ngrams.__file__).with_name("calibration.json")


def load_texts(path) -> list[dict]:
    with open(path, encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def key(row) -> tuple:
    """With a fingerprint of the text, so that a changed text is measured again."""
    return row["id"], row["author"], zlib.crc32(row["text"].encode("utf-8"))


def load_readings(path) -> dict:
    readings = {}
    if Path(path).exists():
        with open(path, "rb") as file:
            while True:
                try:
                    readings.update([pickle.load(file)])
                except EOFError:
                    break
    return readings


def chosen(rows, per_group: int) -> list[dict]:
    """A random sample of every group. The groups take turns, so that a stopped run is still balanced."""
    groups = {}
    for row in rows:
        if row["part"] == "test" or (row["part"] == "threshold" and row["author"] == "human"):
            groups.setdefault((row["language"], row["part"], row["kind"], row["author"]), []).append(row)
    kinds = {language: len({k for lang, _, k, _ in groups if lang == language}) for language in ("bg", "en")}
    queue = []
    for (language, part, _, author), group in sorted(groups.items()):
        random.Random(1).shuffle(group)
        # English has three kinds of texts, so each needs fewer; the human texts for the threshold count most
        size = per_group if language == "bg" else per_group // kinds[language]
        group = group[:size * 3 // 2 if part == "threshold" else size]
        queue += [(i / len(group), row) for i, row in enumerate(group)]
    return [row for _, row in sorted(queue, key=lambda item: item[0])]


def score(args):
    done, started = load_readings(args.out), time.time()
    rows = [row for row in chosen(load_texts(args.texts), args.per_group) if key(row) not in done]
    reader = Reader(args.model)
    with open(args.out, "ab") as out:
        for i, row in enumerate(rows):
            if time.time() - started > args.minutes * 60:
                print(f"{len(rows) - i} texts left")
                return
            pickle.dump((key(row), tuple(column.astype("f4") for column in reader.read(row["text"]))), out)
            out.flush()
    print("all texts are scored")


def measure(args) -> list[dict]:
    """The texts with a reading, each with the raw scores of every detector."""
    readings, rows = load_readings(args.out), []
    for row in load_texts(args.texts):
        if key(row) in readings:
            reading = Reading(*readings[key(row)])
            rows.append({**row, "classifier": ngrams.score(row["text"], row["language"]), "curvature": curvature(reading)})
    return rows


def share_below(human: np.ndarray, scores) -> np.ndarray:
    return np.searchsorted(np.sort(human), scores) / len(human)


def report(args):
    from sklearn.metrics import roc_auc_score
    rows, rng = measure(args), np.random.default_rng(0)
    for language in ("bg", "en"):
        own = [row for row in rows if row["language"] == language]
        human = {d: np.array([r[d] for r in own if r["part"] == "threshold"]) for d in ("classifier", "curvature")}
        for row in own:
            row["both"] = np.mean([share_below(human[d], row[d]) for d in human])
        human["both"] = np.array([r["both"] for r in own if r["part"] == "threshold"])
        test = [row for row in own if row["part"] == "test"]
        for detector, reference in human.items():
            limit = np.quantile(reference, 1 - ALLOWED_FALSE_ALARMS)
            print(f"\n### {language}, {detector} (limit from {len(reference)} human texts)\n")
            print("| Texts | Author | Number | AUC | Flagged | 95% interval |\n|---|---|---|---|---|---|")
            for kind in sorted({r["kind"] for r in test}):
                people = np.array([r[detector] for r in test if r["kind"] == kind and r["author"] == "human"])
                for author in sorted({r["author"] for r in test if r["kind"] == kind}, key=lambda a: (a != "human", a)):
                    found = np.array([r[detector] for r in test if r["kind"] == kind and r["author"] == author])
                    auc = "" if author == "human" else f"{roc_auc_score([0] * len(people) + [1] * len(found), [*people, *found]):.3f}"
                    flagged = found > limit
                    low, high = np.quantile(flagged[rng.integers(0, len(flagged), (4000, len(flagged)))].mean(1), [0.025, 0.975])
                    print(f"| {kind} | {author} | {len(found)} | {auc} | {flagged.mean():.0%} | {low:.0%} to {high:.0%} |")


def beginning(row, reading: Reading, words: int) -> dict:
    """The scores for the first words of a text. The reading of a beginning is the beginning of the reading."""
    all_words = row["text"].split()
    tokens = max(5, round(len(reading.log_p) * min(1, words / len(all_words))))
    return {"classifier": ngrams.score(" ".join(all_words[:words]), row["language"]),
            "curvature": curvature(Reading(*(column[:tokens] for column in reading)))}


def calibrate(args):
    """
    Keeps the scores of the human texts at 201 even steps, enough to say how unusual a new text is.

    Once for every length, because the scores of short texts vary more: with the limit for 200 words,
    16 to 20% of the human texts of 50 words would be accused instead of 5%.
    """
    readings, table = load_readings(args.out), {}
    human = [row for row in load_texts(args.texts) if row["author"] == "human" and key(row) in readings]
    for language in ("bg", "en"):
        own = [row for row in human if row["language"] == language]
        for words in LENGTHS:
            scores = [beginning(row, Reading(*readings[key(row)]), words) for row in own]
            for detector in ("classifier", "curvature"):
                steps = np.quantile([s[detector] for s in scores], np.linspace(0, 1, 201))
                table.setdefault(detector, {}).setdefault(language, {})[words] = [round(float(x), 3) for x in steps]
        print(language, len(own), "human texts")
    CALIBRATION.write_text(json.dumps(table) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("score", "report", "calibrate"))
    parser.add_argument("--texts", required=True)
    parser.add_argument("--model")
    parser.add_argument("--out", required=True)
    parser.add_argument("--per-group", type=int, default=200)
    parser.add_argument("--minutes", type=float, default=1e9, help="stop after this time")
    arguments = parser.parse_args()
    {"score": score, "report": report, "calibrate": calibrate}[arguments.action](arguments)
