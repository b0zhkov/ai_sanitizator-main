"""
Measures how each step of the pipeline changes what a detector says.

Detectors (all of them public, so the numbers can be reproduced):
- perplexity under GPT-2,
- the Fast-DetectGPT curvature (Bao et al. 2024), with GPT-2 as the only model,
- OpenAI's RoBERTa classifier for GPT-2 output (Solaiman et al. 2019).

These stand in for commercial detectors and say nothing definite about Originality.ai.

    pip install torch transformers scikit-learn
    python evaluation/ablation.py score  --data ghostbuster-data --models models --out scores
    python evaluation/ablation.py report --out scores

--data    https://github.com/vivek3141/ghostbuster-data
--models  "gpt2" and "roberta" folders, each with config.json, vocab.json, merges.txt, pytorch_model.bin
Scoring can be split between processes with --shard 0/4, --shard 1/4 and so on.
"""
import argparse
import glob
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _paths  # noqa: E402,F401

import imperfection_injector as imperfections  # noqa: E402
import post_humanizer  # noqa: E402
from text_sanitization.changes_log import build_changes_log  # noqa: E402

MAX_TOKENS = 256
MIN_WORDS = 150
DOMAINS = ("essay", "reuter", "wp")
AUTHORS = ("human", "gpt", "claude")


def _insert(character, share):
    return lambda text: ''.join(c + (character if random.random() < share else '') for c in text)


def _typos(text):
    imperfections._load_typos_csv()
    return imperfections._fuzz_spelling(text)


STEPS = {
    "original": lambda text: text,
    "sanitized": lambda text: build_changes_log(text)[0],
    "contractions": post_humanizer.contract,
    "typos": _typos,
    "ampersands": imperfections._swap_ampersands,
    "double spaces": lambda text: re.sub(r'([.!?])\s+(?=[A-Z])', r'\1  ', text),
    "medium strength": lambda text: post_humanizer.humanize(text, "medium"),
    "aggressive strength": lambda text: post_humanizer.humanize(text, "aggressive"),
    "zero-width 5%": _insert('\u200b', 0.05),
    "zero-width 5%, sanitized": lambda text: build_changes_log(_insert('\u200b', 0.05)(text))[0],
}
HUMAN_STEPS = ("original", "sanitized")


class Detectors:
    def __init__(self, folder):
        import torch
        import transformers as tf
        self.torch = torch
        torch.set_num_threads(1)
        gpt2, roberta = Path(folder, "gpt2"), Path(folder, "roberta")
        self.gpt2_tokens = tf.GPT2TokenizerFast(str(gpt2 / "vocab.json"), str(gpt2 / "merges.txt"))
        self.gpt2 = tf.GPT2LMHeadModel.from_pretrained(gpt2).eval()
        self.roberta_tokens = tf.RobertaTokenizerFast(str(roberta / "vocab.json"), str(roberta / "merges.txt"))
        config = tf.RobertaConfig.from_json_file(str(roberta / "config.json"))
        config.num_labels = 2
        self.roberta = tf.RobertaForSequenceClassification(config).eval()
        weights = torch.load(roberta / "pytorch_model.bin", map_location="cpu", weights_only=True)
        missing = self.roberta.load_state_dict(weights, strict=False).missing_keys
        if missing:
            raise ValueError(f"RoBERTa weights are incomplete: {missing}")

    def score(self, text):
        """Every score is oriented so that higher means "more likely AI"."""
        with self.torch.no_grad():
            ids = [self.gpt2_tokens.bos_token_id] + self.gpt2_tokens(text)["input_ids"][:MAX_TOKENS]
            ids = self.torch.tensor([ids])
            log_p = self.gpt2(ids).logits[0, :-1].log_softmax(-1)
            actual = log_p.gather(-1, ids[0, 1:, None])[:, 0]
            p = log_p.exp()
            mean = (p * log_p).sum(-1)
            variance = (p * log_p.square()).sum(-1) - mean.square()
            curvature = (actual.sum() - mean.sum()) / variance.sum().sqrt()

            tokens = self.torch.tensor([self.roberta_tokens(text)["input_ids"][:MAX_TOKENS]])
            fake = self.roberta(input_ids=tokens).logits.softmax(-1)[0, 0]
        return {"GPT-2 perplexity": actual.mean().item(), "Fast-DetectGPT": curvature.item(), "RoBERTa": fake.item()}


def sample_texts(data, per_group):
    random.seed(0)
    for domain in DOMAINS:
        for author in AUTHORS:
            files = sorted(f for f in glob.glob(f"{data}/{domain}/{author}/**/*.txt", recursive=True) if "logprob" not in f)
            random.shuffle(files)
            texts = (Path(f).read_text(encoding="utf-8", errors="ignore").strip() for f in files)
            long_enough = (t for t in texts if len(t.split()) >= MIN_WORDS)
            yield from ((author, text) for _, text in zip(range(per_group), long_enough))


def score(args):
    shard, shards = map(int, args.shard.split('/'))
    detectors = Detectors(args.models)
    rows = []
    for i, (author, text) in enumerate(sample_texts(args.data, args.per_group)):
        if i % shards != shard:
            continue
        for step in HUMAN_STEPS if author == "human" else STEPS:
            random.seed(i)
            rows.append({"text": i, "author": author, "step": step, **detectors.score(STEPS[step](text))})
    Path(args.out).mkdir(parents=True, exist_ok=True)
    Path(args.out, f"scores_{shard}.json").write_text(json.dumps(rows))


def report(args):
    import numpy as np
    from sklearn.metrics import roc_auc_score
    rows = [r for f in sorted(Path(args.out).glob("scores_*.json")) for r in json.loads(f.read_text())]
    rng = np.random.default_rng(0)

    def scores(detector, step, human):
        chosen = [r for r in rows if r["step"] == step and (r["author"] == "human") == human]
        return np.array([r[detector] for r in sorted(chosen, key=lambda r: r["text"])])

    for detector in ("GPT-2 perplexity", "Fast-DetectGPT", "RoBERTa"):
        human, original = scores(detector, "original", True), scores(detector, "original", False)
        # the detector may wrongly accuse 5% of the human texts, as in RAID
        limit = np.quantile(human, 0.95)
        false_alarms = (scores(detector, "sanitized", True) > limit).mean()
        print(f"\n### {detector} ({len(human)} human, {len(original)} AI; "
              f"human texts flagged after sanitizing: {false_alarms:.0%})\n")
        print("| Step | AUC | Detected | Change, points | 95% interval |\n|---|---|---|---|---|")
        for step in STEPS:
            changed = scores(detector, step, False)
            auc = roc_auc_score([0] * len(human) + [1] * len(changed), [*human, *changed])
            difference = 100 * ((changed > limit).astype(float) - (original > limit))
            samples = difference[rng.integers(0, len(difference), (4000, len(difference)))].mean(1)
            low, high = np.quantile(samples, [0.025, 0.975])
            print(f"| {step} | {auc:.3f} | {(changed > limit).mean():.0%} | {difference.mean():+.1f} | {low:+.1f} to {high:+.1f} |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("score", "report"))
    parser.add_argument("--data")
    parser.add_argument("--models")
    parser.add_argument("--out", required=True)
    parser.add_argument("--per-group", type=int, default=25)
    parser.add_argument("--shard", default="0/1")
    arguments = parser.parse_args()
    score(arguments) if arguments.action == "score" else report(arguments)
