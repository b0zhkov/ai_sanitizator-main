import pytest

from output_cleaner import strip_commentary

TEXT = "The river rose.\n\nPeople left the town."


@pytest.mark.parametrize("answer", [
    # as written by Llama 3.1 8B in evaluation/
    f"Here's a rewritten version of the draft text, following the Hemingway Rule:\n\n{TEXT}",
    f"I'll write a fresh, shorter version of the draft based on the Hemingway Rule.\n\n{TEXT}",
    f"Here is the rewritten text:\n{TEXT}",
    f"<new_text>\n{TEXT}\n</new_text>\n\nI've applied the Hemingway Rule to create a new version of the text.",
    f"{TEXT}\n\n(Note: I've kept the original narrative intact while applying the Hemingway Rule.)",
    f"{TEXT}\n\nI made the following changes to the original text:\n\n* Removed filler words\n* Shorter sentences",
    f"{TEXT}\n\nI made sure to keep the following elements:\n\n* Mary\n* Holm",
    f"Based on the analysis, I will rewrite the draft text.\n\n**Fresh Draft**\n\n{TEXT}",
    f"After re-reading the draft, I've written a fresh version:\n\n{TEXT}",
    TEXT,
])
def test_only_the_rewrite_remains(answer):
    assert strip_commentary(answer) == TEXT


@pytest.mark.parametrize("text", [
    "Here is the house where I was born.\n\nIt is small.",
    "The town changed.\n\nI have lived here for years.",
    "The town changed.\n\nNote the bridge on the left.",
    "Here's a new version of the law.",
    "Based on true events.\n\nThe town changed.",
    "",
])
def test_text_that_only_sounds_like_a_comment_stays(text):
    assert strip_commentary(text) == text
