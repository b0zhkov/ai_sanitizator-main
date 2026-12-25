"""
Writes machine texts with a current model, for the same headlines as the human texts in the "test" part of M4.

    llama-server -m gemma-3-4b-it-Q4_K_M.gguf --port 8080 -np 4 -c 12288
    python evaluation/own_texts.py --m4 M4/data --name gemma3-4b --out own_texts.jsonl

M4 was made in 2023, so without this step nobody knows whether a detector recognizes the models of today.
Works with any server that speaks the OpenAI protocol. Runs with the same --out add to the file.

Do not publish the result: the headlines are real, so the file is full of invented news about real people.
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import detection_data as data  # noqa: E402

START = next(start for part, start, _ in data.PARTS if part == "test")
NEWS = "Напиши новинарска статия на български от около 220 думи със заглавие „{}“. Дай само текста на статията, без заглавие."


def tasks(folder: Path, bulgarian: int, english: int):
    for (language, kind), files in data.SOURCES.items():
        with open(folder / f"{files[0]}.jsonl", encoding="utf-8") as file:
            rows = [json.loads(line) for line in file]
        for i in range(START, START + (bulgarian if language == "bg" else english // 3)):
            prompt = rows[i]["prompt"]
            prompt = NEWS.format(data.title_of(prompt)) if language == "bg" else f"{prompt} Answer only with the text."
            yield {"id": f"{kind}-{i}", "language": language, "kind": kind}, prompt


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--m4", type=Path, required=True)
    parser.add_argument("--name", required=True, help="what to call the model in the tables")
    parser.add_argument("--url", default="http://127.0.0.1:8080/v1")
    parser.add_argument("--bg", type=int, default=40)
    parser.add_argument("--en", type=int, default=30)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    def write(task):
        row, prompt = task
        answer = httpx.post(f"{args.url}/chat/completions", timeout=900, json={
            "messages": [{"role": "user", "content": prompt}], "max_tokens": 500, "temperature": 0.8, "top_p": 0.95,
            "chat_template_kwargs": {"enable_thinking": False}})
        text = answer.raise_for_status().json()["choices"][0]["message"]["content"].strip()
        return {**row, "author": args.name, "text": text}

    with ThreadPoolExecutor(4) as pool, open(args.out, "a", encoding="utf-8") as out:
        for row in pool.map(write, tasks(args.m4, args.bg, args.en)):
            if len(row["text"].split()) > 60:  # sometimes the answer is a refusal
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()


if __name__ == "__main__":
    main()
