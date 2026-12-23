"""
This file is responsible for injecting imperfections into the text:
occasional typos from `typos.csv` and "&" in place of "and".

They run only at the "aggressive" strength, because they trade quality for a small gain.
In our ablation (docs/obosnovka-na-popravkite.md) they lower the scores of older detectors,
while in RAID (Dugan et al. 2024) misspelling barely moves the strongest ones.
Double spaces after a full stop used to be here too. They made no reliable difference to
any of the detectors we measured, so they are gone.
"""
import os
import csv
import re
import random

import _paths  # noqa: E402 — centralised path setup

_COMMON_TYPOS = {}
_CONTRACTION_TYPOS = {}
_DATA_DIR = os.path.dirname(os.path.abspath(__file__))
_typos_loaded = False

def _load_typos_csv():
    global _COMMON_TYPOS, _CONTRACTION_TYPOS, _typos_loaded
    if _typos_loaded:
        return
        
    filepath = os.path.join(_DATA_DIR, "typos.csv")
    if not os.path.exists(filepath):
        _typos_loaded = True
        return
        
    with open(filepath, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            original = row.get("Original", "").strip().lower()
            typo = row.get("Typo", "").strip()
            t_type = row.get("Type", "").strip().lower()
            
            if original and typo:
                if t_type == "word":
                    _COMMON_TYPOS[original] = typo
                elif t_type == "contraction":
                    _CONTRACTION_TYPOS[original] = typo
                    
    _typos_loaded = True

# probability rates for each type of imperfection — tuned to feel subtle
_TYPO_RATE = 0.05              # rare typos, just enough to be believable
_CONTRACTION_TYPO_RATE = 0.15  # contraction errors are more common in real typing
_AMPERSAND_RATE = 0.25         # "and" → "&" swap


def _fuzz_spelling(text: str) -> str:
    # split on whitespace and punctuation but keep delimiters in the list
    words = re.split(r'(\s+|[.,;!?])', text)
    result = []
    
    for w in words:
        if not w or w.isspace() or re.match(r'[.,;!?]', w):
            result.append(w)
            continue
            
        w_lower = w.lower()
        new_w = w
        
        if w_lower in _COMMON_TYPOS and random.random() < _TYPO_RATE:
            new_w = _COMMON_TYPOS[w_lower]
            if w[0].isupper():
                new_w = new_w.capitalize()
        elif w_lower in _CONTRACTION_TYPOS and random.random() < _CONTRACTION_TYPO_RATE:
            new_w = _CONTRACTION_TYPOS[w_lower]
            if w[0].isupper():
                new_w = new_w.capitalize()
                
        result.append(new_w)
        
    return "".join(result)


def _swap_ampersands(text: str) -> str:
    return ' '.join(
        '&' if word.lower() == "and" and random.random() < _AMPERSAND_RATE else word
        for word in text.split(' ')
    )


def inject_imperfections(text: str) -> str:
    if not text:
        return text
        
    _load_typos_csv()
    
    text = _fuzz_spelling(text)
    return _swap_ampersands(text)
