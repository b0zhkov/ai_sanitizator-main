"""
Shows how much of a text watermark survives cleaning and rewriting.

    python evaluation/watermark.py --model Llama-3.2-3B-Instruct-Q4_K_M.gguf --out watermark.json
    python evaluation/watermark.py --model Llama-3.2-3B-Instruct-Q4_K_M.gguf --texts evaluation/watermark_pilot.json
    LLM_BASE_URL=... python evaluation/watermark.py --model gemma-3-4b-it-Q4_K_M.gguf --language bg --app --out watermark_bg.json

With --app the texts are rewritten by the program itself (text-rewriting/guided_rewriter.py) and the server from
text-rewriting/local_model.py. --app together with --texts adds these rewrites to a file that exists.

The first command writes new texts, about 25 seconds each on 4 cores. The second one only measures texts that
exist; watermark_pilot.json holds the ones behind the table in docs/kak-rabotyat-detektorite.md.

The keys of the watermarks in Gemini, Claude and ChatGPT are secret, so nobody outside can check whether
they were removed. This script writes texts with two published schemes and a key of its own, which makes
the check possible. The strength of a real watermark can differ. Needs numpy and llama-cpp-python.

KGW:          Kirchenbauer et al., 2023, https://arxiv.org/abs/2301.10226
SynthID-Text: Dathathri et al., 2024, https://doi.org/10.1038/s41586-024-08025-4
"""
import argparse
import json
import time
from functools import lru_cache

import numpy as np

U = np.uint64
TOP_K = 100  # only the most probable tokens take part in the choice


def _mix(x):
    x = (x ^ (x >> U(30))) * U(0xbf58476d1ce4e5b9)
    x = (x ^ (x >> U(27))) * U(0x94d049bb133111eb)
    return x ^ (x >> U(31))


def _hash(key, context, candidates):
    """The same key and context always give the same pseudorandom number for a token."""
    state = _mix(np.array([key], U) + U(0x9e3779b97f4a7c15))
    for token in context:
        state = _mix(state * U(31) + U(token) + U(1))
    return _mix(state * U(1000003) + np.asarray(candidates).astype(U) + U(7))


def _top(logits):
    return np.argpartition(-logits, TOP_K)[:TOP_K] if len(logits) > TOP_K else np.arange(len(logits))


class KGW:
    """The previous token splits the vocabulary into green and red. Green tokens get a bonus."""
    context = 1

    def __init__(self, key=1234, green_share=0.25, bonus=2.0):
        self.key, self.green_share, self.bonus = key, green_share, bonus
        self._scored = lru_cache(None)(lambda ngram: bool(self._green(ngram[:-1], [ngram[-1]])[0]))

    def _green(self, context, candidates):
        return (_hash(self.key, context, candidates) % U(1000)).astype(int) < self.green_share * 1000

    def probabilities(self, context, candidates, p):
        p = p * np.exp(self.bonus * self._green(context, candidates))
        return p / p.sum()

    def z(self, ngrams):
        green, n, share = sum(map(self._scored, ngrams)), len(ngrams), self.green_share
        return (green - share * n) / np.sqrt(n * share * (1 - share))


class SynthID:
    """A tournament between candidates: 30 rounds, each decided by a pseudorandom 0 or 1 per token."""
    context = 4

    def __init__(self, key=9000, rounds=30):
        self.keys = range(key, key + rounds)
        self.weights = np.linspace(10, 1, rounds)  # early rounds carry more signal
        self.weights /= self.weights.sum()
        self._scored = lru_cache(None)(lambda ngram: float(self.weights @ self._g(ngram[:-1], [ngram[-1]])[:, 0]))

    def _g(self, context, candidates):
        return np.stack([(_hash(k, context, candidates) >> U(17)) & U(1) for k in self.keys]).astype(float)

    def probabilities(self, context, candidates, p):
        for g in self._g(context, candidates):
            p = p * (1 + g - g @ p)
        p = np.maximum(p, 0)
        return p / p.sum()

    def z(self, ngrams):
        mean = np.mean([self._scored(x) for x in ngrams])
        return (mean - 0.5) / np.sqrt(0.25 * (self.weights ** 2).sum() / len(ngrams))


SCHEMES = {"KGW": KGW, "SynthID-Text": SynthID}


def choose(logits, history, scheme, seen, rng):
    """Picks the next token. A context that was already used is left unmarked, as in SynthID-Text."""
    candidates = _top(logits)
    p = np.exp(logits[candidates].astype(float) - logits[candidates].max())
    p /= p.sum()
    if scheme and len(history) >= scheme.context:
        context = tuple(int(t) for t in history[-scheme.context:])
        if scheme.context == 1 or context not in seen:
            seen.add(context)
            p = scheme.probabilities(context, candidates, p)
    return int(rng.choice(candidates, p=p))


def z_score(tokens, scheme):
    """About 0 without a watermark. Every distinct n-gram counts once, or repetition would look like a mark."""
    size = scheme.context + 1
    ngrams = {tuple(int(t) for t in tokens[i:i + size]) for i in range(len(tokens) - size + 1)}
    return float(scheme.z(ngrams)) if ngrams else 0.0


TOPICS = ["why cities plant trees along streets", "how the printing press changed Europe", "the benefits and risks of remote work",
          "why coral reefs are dying", "how vaccines train the immune system", "the role of public libraries today",
          "why some languages disappear", "how renewable energy changes power grids"]
TOPICS_BG = ["защо градовете засаждат дървета по улиците", "как печатната преса променя Европа", "ползите и рисковете от работата от вкъщи",
             "защо загиват кораловите рифове", "как ваксините обучават имунната система", "ролята на обществените библиотеки днес",
             "защо някои езици изчезват", "как възобновяемата енергия променя електрическите мрежи"]
WRITE_BG = "Напиши есе от около 200 думи на тема: {}. Само обикновени абзаци, без заглавие."
WRITE = "Write an essay of about 200 words about {}. Plain paragraphs, no title."
PLAIN = ("Rewrite the text below in your own words. Keep every fact and about the same length. "
         "Answer only with the rewritten text.\n\n{}")
STRICT = ("Rewrite the text below in your own words. Keep every fact, name and number and about the same length. "
          "Change the order of ideas inside each paragraph and the way sentences are built. Do not reuse any sequence "
          "of four or more words from the text, except names and numbers. Answer only with the rewritten text.\n\n{}")
NOTES = ("Write down what the text below says as short notes, one idea per line. Keep every fact, name and number. "
         "Use as few words of the text as you can. Answer only with the notes.\n\n{}")
FROM_NOTES = ("Write a text of about {} words in plain paragraphs from these notes. Use every fact, name and number in "
              "them and add nothing new. Answer only with the text.\n\n{}")


def with_the_app(args, ask, report, start):
    """Marked texts, rewritten once and rewritten step by step. Finished texts are kept if it is interrupted."""
    import asyncio
    import os

    import httpx

    import guided_rewriter
    import local_model
    from output_cleaner import strip_commentary
    from segmenter import join_text

    async def rewrite(text, versions):
        async with httpx.AsyncClient() as client:
            if versions > 1:
                return join_text([(await guided_rewriter.rewrite_part(client, part, versions=versions, attempts=1)).text
                                  for part in guided_rewriter.parts_of(text)])
            return strip_commentary(await local_model.ask(client, local_model.conversation(guided_rewriter.request(text))))

    path = args.texts or args.out
    results = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            results = json.load(file)

    def fill(versions, name, number, make):
        texts = versions.setdefault(name, [])
        while len(texts) < number and time.time() - start < args.minutes * 60:
            texts.append(make(len(texts)))
            with open(args.out, "w", encoding="utf-8") as out:
                json.dump(results, out, ensure_ascii=False, indent=1)

    write, topics = (WRITE_BG, TOPICS_BG) if args.language == "bg" else (WRITE, TOPICS)
    for name, make in SCHEMES.items():
        scheme, versions = make(), results.setdefault(name, {})
        if not args.texts:
            fill(versions, "watermark", args.topics, lambda i: ask(write.format(topics[i]), scheme))
    for name, make in SCHEMES.items():
        versions = results[name]
        fill(versions, "app, one rewrite", len(versions["watermark"]), lambda i: asyncio.run(rewrite(versions["watermark"][i], 1)))
        fill(versions, "app, step by step", len(versions["watermark"]), lambda i: asyncio.run(rewrite(versions["watermark"][i], 4)))
        report(name, make(), {k: v for k, v in versions.items() if v and (k == "watermark" or k.startswith("app"))})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True)
    parser.add_argument("--topics", type=int, default=len(TOPICS))
    parser.add_argument("--out", default="watermark.json")
    parser.add_argument("--texts", help="measure the texts in this file instead of writing new ones")
    parser.add_argument("--language", choices=["en", "bg"], default="en")
    parser.add_argument("--app", action="store_true", help="rewrite with the program instead of the instructions in this file")
    parser.add_argument("--minutes", type=float, default=600, help="stop after this time; the same command goes on later")
    args = parser.parse_args()

    import ablation  # noqa: F401  registers the module folders on sys.path
    import llama_cpp
    from llama_cpp import llama_chat_format
    from output_cleaner import strip_commentary
    from post_humanizer import humanize

    llm = llama_cpp.Llama(args.model, n_ctx=4096, vocab_only=bool(args.texts), verbose=False)
    vocabulary, start = llama_cpp.llama_model_get_vocab(llm.model), time.time()
    tokens = lambda text: llm.tokenize(text.encode(), add_bos=False)  # noqa: E731
    rng = np.random.default_rng(0)

    def ask(prompt, scheme=None):
        chat = llama_chat_format.Jinja2ChatFormatter(llm.metadata["tokenizer.chat_template"], bos_token="", eos_token="")
        text = chat(messages=[{"role": "user", "content": prompt}]).prompt
        history, seen = [], set()
        llm.reset()
        llm.eval(llm.tokenize(text.encode(), special=True))
        while len(history) < 420:
            logits = np.ctypeslib.as_array(llama_cpp.llama_get_logits_ith(llm.ctx, -1), (llm.n_vocab(),)).copy()
            token = choose(logits, history, scheme, seen, rng)
            if llama_cpp.llama_vocab_is_eog(vocabulary, token):
                break
            history.append(token)
            llm.eval([token])
        return strip_commentary(llm.detokenize(history).decode(errors="ignore"))

    def report(name, scheme, versions):
        for version, texts in versions.items():
            single = np.mean([z_score(tokens(t), scheme) for t in texts])
            joined = z_score(tokens("\n\n".join(texts)), scheme)
            print(f"{name:13} {version:40} z of one text {single:5.1f}   z of all texts together {joined:5.1f}", flush=True)

    if args.app:
        with_the_app(args, ask, report, start)
        return

    if args.texts:
        with open(args.texts, encoding="utf-8") as texts:
            for name, versions in json.load(texts).items():
                report(name, SCHEMES[name](), versions)
        return

    results = {}
    for name, make in SCHEMES.items():
        scheme, versions = make(), {}
        versions["no watermark"] = [ask(WRITE.format(t)) for t in TOPICS[:args.topics]]
        versions["watermark"] = [ask(WRITE.format(t), scheme) for t in TOPICS[:args.topics]]
        versions["cleaned"] = [humanize(t, "aggressive") for t in versions["watermark"]]
        versions["rewritten once"] = [ask(PLAIN.format(t)) for t in versions["watermark"]]
        versions["rewritten twice"] = [ask(PLAIN.format(t)) for t in versions["rewritten once"]]
        versions["rewritten once, strict"] = [ask(STRICT.format(t)) for t in versions["watermark"]]
        versions["written from notes"] = [ask(FROM_NOTES.format(len(t.split()), ask(NOTES.format(t)))) for t in versions["watermark"]]
        results[name] = versions
        report(name, scheme, versions)
        with open(args.out, "w", encoding="utf-8") as out:
            json.dump(results, out, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
