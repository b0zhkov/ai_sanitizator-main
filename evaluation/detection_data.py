"""
Builds the texts on which the detectors are measured, in Bulgarian and in English.

    git clone --depth 1 https://github.com/mbzuai-nlp/M4
    python evaluation/detection_data.py --m4 M4/data --own own_texts.jsonl --out texts.jsonl

Human texts and texts by ChatGPT (gpt-3.5-turbo) and text-davinci-003 come from M4 (Wang et al., 2024,
https://arxiv.org/abs/2305.14902). The Bulgarian part is news from before 2018, so nobody could have used
a language model for it. own_texts.py writes texts by newer models for the same headlines.
--wiki adds human texts of another kind, the Bulgarian Wikipedia before 2020:
https://storage.googleapis.com/tfds-data/datasets/wiki40b/bg/1.3.0/wiki40b-test.tfrecord-00000-of-00001

A human text and the machine texts for the same headline always land in the same part, "train", "threshold"
or "test". Otherwise a detector could recognise the subject instead of the author.
"""
import argparse
import json
import random
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _paths  # noqa: E402,F401
from text_sanitization.changes_log import build_changes_log  # noqa: E402

WORDS = 200      # every text is cut to this length, because longer ones are easier to recognise
MIN_WORDS = 120  # after cutting back to the end of a sentence
SOURCES = {  # language, kind of text -> files of M4
    ("bg", "news"): ("bulgarian_true_and_fake_news_chatGPT", "bulgarian_true_and_fake_news_davinci"),
    ("en", "wikipedia"): ("wikipedia_chatgpt", "wikipedia_davinci"),
    ("en", "reddit"): ("reddit_chatGPT", "reddit_davinci"),
    ("en", "arxiv"): ("arxiv_chatGPT", "arxiv_davinci"),
}
MODELS = ("gpt-3.5", "davinci-003")
PARTS = (("train", 0, 2000), ("threshold", 2000, 2500), ("test", 2500, 3000))


def same_format(text: str, title: str = "") -> str:
    """
    Removes the differences that come from how the texts were collected and not from who wrote them.

    In the Bulgarian part of M4 every machine text has line breaks and no human text does, and the human
    ones often miss the space after a full stop. A detector trained on that would look perfect
    and would have learned nothing about writing.
    """
    text = build_changes_log(text)[0]
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?<=[a-zа-я]{2}[.!?])(?=[A-ZА-Я])", " ", text)
    title = re.sub(r"\s+", " ", title).strip()
    if title and text.lower().startswith(title.lower()):
        text = text[len(title):].lstrip(' "\'.:-')
    return text


def cut(text: str, words: int = WORDS) -> str:
    """At most `words` words, up to the end of a sentence. Empty if that leaves too little."""
    text = " ".join(text.split()[:words])
    ends = [m.end() for m in re.finditer(r"[.!?][\"'”“)]?(?=\s|$)", text)]
    text = text[:ends[-1]] if ends else ""
    return text if len(text.split()) >= MIN_WORDS else ""


def title_of(prompt) -> str:
    found = re.search(r"(?:заглавие|title:?)\s*[\"„]?(.+?)[\"“]?(?:,\s+the article|\.\s+Describe|$)", str(prompt), re.S)
    return found.group(1) if found else ""


def m4_texts(folder: Path, per_part: dict):
    for (language, kind), files in SOURCES.items():
        tables = [[json.loads(line) for line in open(folder / f"{name}.jsonl", encoding="utf-8")] for name in files]
        for part, start, end in PARTS:
            order = list(range(start, min(end, *map(len, tables))))
            random.Random(f"{kind} {part}").shuffle(order)
            wanted = per_part[part] // sum(lang == language for lang, _ in SOURCES)
            for i in order[:wanted]:
                title = title_of(tables[0][i]["prompt"])
                versions = [("human", tables[0][i]["human_text"])]
                versions += [(model, table[i]["machine_text"]) for model, table in zip(MODELS, tables)]
                for author, text in versions:
                    yield {"id": f"{kind}-{i}", "language": language, "kind": kind, "part": part, "author": author,
                           "text": cut(same_format(str(text), title))}


def own_texts(path: Path):
    for line in open(path, encoding="utf-8"):
        row = json.loads(line)
        yield {"id": row["id"], "language": row["language"], "kind": row["kind"], "part": "test",
               "author": row["author"], "text": cut(same_format(row["text"]))}


def wiki_texts(path: Path, number: int):
    """wiki40b marks the structure of an article with _START_PARAGRAPH_ and similar words."""
    found = 0
    for i, record in enumerate(_tfrecords(path)):
        article = _text_field(record)
        paragraphs = re.findall(r"_START_PARAGRAPH_\s*(.+?)(?=\s*_START_|\s*$)", article, re.S)
        text = cut(same_format(" ".join(paragraphs).replace("_NEWLINE_", " ")))
        if text:
            yield {"id": f"wiki-{i}", "language": "bg", "kind": "wikipedia", "part": "test", "author": "human", "text": text}
            found += 1
        if found == number:
            return


def _tfrecords(path: Path):
    """Length (8 bytes), checksum (4), data, checksum (4), over and over."""
    with open(path, "rb") as file:
        while header := file.read(12):
            data = file.read(struct.unpack("<Q", header[:8])[0])
            file.read(4)
            yield data


def _text_field(record: bytes) -> str:
    """The field called "text" in a tf.train.Example, read without installing TensorFlow."""
    def number(at):
        value = shift = 0
        while True:
            byte = record[at]
            value, shift, at = value | (byte & 127) << shift, shift + 7, at + 1
            if byte < 128:
                return value, at

    # "\n" + length + "text", then three nested messages, each a tag byte and a length
    at = record.index(b"\n\x04text") + 6
    for _ in range(3):
        size, at = number(at + 1)
    return record[at:at + size].decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--m4", type=Path, required=True)
    parser.add_argument("--own", type=Path)
    parser.add_argument("--wiki", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--train", type=int, default=1500, help="headlines per language")
    parser.add_argument("--threshold", type=int, default=500)
    parser.add_argument("--test", type=int, default=500)
    args = parser.parse_args()

    rows = list(m4_texts(args.m4, vars(args)))
    if args.own:
        rows += own_texts(args.own)
    if args.wiki:
        rows += wiki_texts(args.wiki, args.test)
    rows = [row for row in rows if row["text"]]
    with open(args.out, "w", encoding="utf-8") as out:
        out.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)

    counts = {}
    for row in rows:
        key = (row["language"], row["part"], row["kind"], row["author"])
        counts[key] = counts.get(key, 0) + 1
    for key, count in sorted(counts.items()):
        print(*(f"{value:10}" for value in key), count)


if __name__ == "__main__":
    main()
