import random

import pytest

from post_humanizer import contract, humanize


@pytest.mark.parametrize("text, expected", [
    ("I do not know.", "I don't know."),
    ("They are here and it is raining.", "They're here and it's raining."),
    ("Do not go. I have seen it.", "Don't go. I've seen it."),
    ("They have never been there.", "They've never been there."),
    ("I have not seen it.", "I haven't seen it."),
    ("We have to go", "We have to go"),
    ("It is not only cheap but fast.", "It's not only cheap but fast."),
    ("Let us begin.", "Let's begin."),
])
def test_contracts_where_english_does(text, expected):
    assert contract(text) == expected


@pytest.mark.parametrize("text", [
    "Yes, I am.",
    "I know what it is.",
    "Nobody knows where they are today.",
    "It works better than it is described",
    "They have a car.",
    "You have two options.",
    "This can not only help but also harm.",
    "That is, the first one.",
    'She said "I do not agree" and left.',
    "DO NOT TOUCH",
    "I would, if asked.",
    "Let us, the people, decide.",
    "They let us know.",
])
def test_leaves_the_full_form_where_a_contraction_is_wrong(text):
    assert contract(text) == text


def test_strength_decides_how_much_changes():
    text = "I do not receive the letters and the parcels. " * 40
    random.seed(0)
    light, medium, aggressive = (humanize(text, s) for s in ("light", "medium", "aggressive"))
    assert light == text
    assert medium == text.replace("do not", "don't")
    assert "recieve" in aggressive and "&" in aggressive
    assert "  " not in aggressive
