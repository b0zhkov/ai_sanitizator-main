"""
Reads a text with a language model and records how expected every token was.

A model that writes picks likely words almost all the time, a person does not. Every detector that
needs no training data is built on this difference, so they all start from the numbers collected here.
The model is a GGUF file, the same format the local rewriting uses, and it runs without a graphics card.

It has to know the language of the text. GPT-2, which most papers use, was trained on English only:
it breaks Bulgarian words into bytes and finds all of it equally surprising.
"""
import os
from typing import NamedTuple

import numpy as np

_BATCH = 128  # the full probability table of this many tokens is in memory at once


class Reading(NamedTuple):
    """One value per token, starting from the second one."""
    log_p: np.ndarray     # how probable the token was, as a logarithm
    expected: np.ndarray  # what log_p would be on average if the model itself chose the token
    variance: np.ndarray  # how much log_p would vary in that case
    rank: np.ndarray      # 0 if the token was the most probable one, 1 for the second and so on


class Reader:
    def __init__(self, model_path: str, max_tokens: int = 1024, threads: int | None = None):
        import llama_cpp
        self._lib = llama_cpp
        self._llm = llama_cpp.Llama(str(model_path), n_ctx=max_tokens, n_batch=_BATCH, n_ubatch=_BATCH,
                                    n_threads=threads or os.cpu_count(), verbose=False)
        self.max_tokens = max_tokens
        self._start = llama_cpp.llama_vocab_get_add_bos(llama_cpp.llama_model_get_vocab(self._llm.model))
        self._batch = llama_cpp.llama_batch_init(_BATCH, 0, 1)
        self._last = [], None  # the tokens that were read last, and their reading

    def tokenize(self, text: str) -> list[int]:
        return self._llm.tokenize(text.encode("utf-8"), add_bos=self._start)

    def logits(self, tokens: list[int], first: int = 0):
        """
        Yields (position of the first row, table with one row of scores per token).
        With `first` the model remembers the tokens before it from the last call, so they have to be the same.
        """
        lib, batch, context = self._lib, self._batch, self._llm.ctx
        self._last = [], None
        lib.llama_memory_seq_rm(lib.llama_get_memory(context), 0, first, -1)
        for start in range(first, len(tokens), _BATCH):
            chunk = tokens[start:start + _BATCH]
            batch.n_tokens = len(chunk)
            for i, token in enumerate(chunk):
                batch.token[i], batch.pos[i], batch.logits[i] = token, start + i, 1
                batch.n_seq_id[i], batch.seq_id[i][0] = 1, 0
            if lib.llama_decode(context, batch) != 0:
                raise RuntimeError("The language model could not read the text.")
            table = np.ctypeslib.as_array(lib.llama_get_logits(context), (len(chunk), self._llm.n_vocab()))
            yield start, table

    def read(self, text: str) -> Reading:
        tokens = self.tokenize(text)[:self.max_tokens]
        # while a text is being written, it is read again and again; only the new end costs time
        old, reading = self._last
        same = next((i for i, (a, b) in enumerate(zip(old, tokens)) if a != b), min(len(old), len(tokens)))
        first = max(0, same - 1)
        parts = [tuple(column[:first] for column in reading)] if first else []
        for start, table in self.logits(tokens, first):
            following = np.array(tokens[start + 1:start + 1 + len(table)])
            if not len(following):
                break
            p, log_p = probabilities(table[:len(following)])
            actual = log_p[np.arange(len(following)), following]
            expected = np.einsum("ij,ij->i", p, log_p)
            p *= log_p
            variance = np.einsum("ij,ij->i", p, log_p) - expected ** 2
            parts.append((actual, expected, variance, (log_p > actual[:, None]).sum(1)))
        if not parts:
            raise ValueError("The text is too short to be measured.")
        reading = Reading(*(np.concatenate(column) for column in zip(*parts)))
        self._last = tokens, reading
        return reading


def probabilities(scores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Softmax: turns every row of scores into probabilities. Returns them and their logarithms."""
    log_p = scores - scores.max(1, keepdims=True)
    p = np.exp(log_p)
    total = p.sum(1, keepdims=True)
    p /= total
    log_p -= np.log(total)
    return p, log_p


def curvature(reading: Reading) -> float:
    """
    Fast-DetectGPT (Bao et al., 2024, https://arxiv.org/abs/2310.05130), with one model for everything.

    Is the text more probable than what the model would have written by chance? Around 0 means the
    choices are as random as the model's own, higher means a more "obedient" text, probably by a machine.

    The published formula grows with the square root of the length, so the same writing would get different
    scores as a paragraph and as a page. This is the average per token, which stays put.
    """
    return float((reading.log_p - reading.expected).mean() / np.sqrt(reading.variance.mean()))


def binoculars(observer: Reader, performer: Reader, text: str) -> float:
    """
    Binoculars (Hans et al., 2024, https://arxiv.org/abs/2401.12070), with the sign turned around.

    How surprising is the text for one model, compared to how surprising the choices of a second model
    are for it? Higher (closer to 0) means more likely a machine. Both models need the same vocabulary.
    """
    tokens = performer.tokenize(text)[:performer.max_tokens]
    surprise = baseline = 0.0
    for (start, first), (_, second) in zip(observer.logits(tokens), performer.logits(tokens)):
        following = tokens[start + 1:start + 1 + len(first)]
        n = len(following)
        if n:
            p, _ = probabilities(first[:n])
            _, log_p = probabilities(second[:n])
            surprise -= log_p[np.arange(n), following].sum()
            baseline -= np.einsum("ij,ij->", p, log_p)
    return float(-surprise / baseline)
