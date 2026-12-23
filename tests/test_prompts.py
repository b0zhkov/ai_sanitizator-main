"""
The original prompt was tuned by hand against Originality.ai, so it must not change by accident.
If you change it on purpose, measure the effect first and then update the hash.
"""
import hashlib

from prompts import FACT_RULES, REWRITING_PROMPTS


def test_original_prompt_is_untouched():
    messages = REWRITING_PROMPTS["free"].format_messages(text="T", analysis="A")
    hashes = [hashlib.sha256(m.content.encode()).hexdigest()[:16] for m in messages]
    assert hashes == ["94fe37ad40db175e", "045906f0f92f0fb8"]


def test_exact_prompt_never_asks_to_drop_facts():
    system, human = REWRITING_PROMPTS["exact"].format_messages(text="T", analysis="A", facts="- 1989")
    for rule in FACT_RULES["free"].values():
        assert rule not in system.content + human.content
    assert "- 1989" in human.content
