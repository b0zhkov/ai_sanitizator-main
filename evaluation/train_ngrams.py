"""
Trains the classifier in detection/ngrams.py on the "train" part of the texts from detection_data.py.

    pip install scikit-learn
    python evaluation/train_ngrams.py --texts texts.jsonl
"""
import argparse
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from detection import ngrams  # noqa: E402


def train(rows: list[dict], features: int) -> dict:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    vectorizer = TfidfVectorizer(analyzer=lambda text: list(ngrams.ngrams(text)), max_features=features, sublinear_tf=True)
    table = vectorizer.fit_transform([row["text"] for row in rows])
    # there are two machine texts for every human one; without balancing the classifier would lean towards "machine"
    model = LogisticRegression(C=10, max_iter=500, class_weight="balanced")
    model.fit(table, [row["author"] != "human" for row in rows])
    names = vectorizer.get_feature_names_out()
    return {"bias": round(float(model.intercept_[0]), 4),
            "rarity": {name: round(float(value), 3) for name, value in zip(names, vectorizer.idf_)},
            "weight": {name: round(float(value), 3) for name, value in zip(names, model.coef_[0])}}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--texts", required=True)
    parser.add_argument("--features", type=int, default=20000)
    parser.add_argument("--out", type=Path, default=ngrams.WEIGHTS)
    args = parser.parse_args()
    with open(args.texts, encoding="utf-8") as file:
        rows = [row for row in map(json.loads, file) if row["part"] == "train"]
    models = {language: train([row for row in rows if row["language"] == language], args.features)
              for language in sorted({row["language"] for row in rows})}
    # mtime=0 keeps the file identical when nothing has changed
    with open(args.out, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as file:
        file.write(json.dumps(models, ensure_ascii=False).encode("utf-8"))
    print({language: len(model["weight"]) for language, model in models.items()}, args.out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
