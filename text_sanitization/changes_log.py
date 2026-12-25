from collections import namedtuple

import strip_inv_chars
import homoglyphs
import normalizator
import html_cleaner
import whitespace_collapser
import pii_redactor
import markdown_stripper
import profanity_filter
import emoji_cleaner

Change = namedtuple('Change', ['description', 'text_before', 'text_after'])


def _apply(steps, text, changes):
    """Run each (description, function) in order and log the ones that changed something.

    A function returns the new text, or the new text together with a number of replacements.
    """
    for description, func in steps:
        result = func(text)
        new_text, count = result if isinstance(result, tuple) else (result, None)
        if new_text != text:
            label = description if count is None else f"{description} ({count} occurrences)"
            changes.append(Change(description=label, text_before=text, text_after=new_text))
            text = new_text
    return text


def _pattern_steps(patterns):
    return [
        (name, lambda text, pattern=pattern, replacement=replacement: pattern.subn(replacement, text))
        for name, pattern, replacement in patterns
    ]


# The order matters:
# - encoding goes first: in misread text a soft hyphen can be half of a real letter
# - hidden characters go before HTML and Markdown, because they can break up the markup,
#   and once more after them, because "&shy;" turns into one
# - lookalikes go after hidden characters, which split words
# - everything invisible goes before the filters that search for words, emails and links
STEPS = [
    ("Fixed Text Encoding", strip_inv_chars.validate_and_fix_encoding),
    ("Restored Cyrillic Letters", strip_inv_chars.restore_cyrillic),
    ("Removed Hidden Characters", strip_inv_chars.strip_hidden_chars),
    ("Stripped HTML Tags", html_cleaner.clean_html),
    ("Stripped Markdown Syntax", markdown_stripper.strip_markdown),
    ("Removed Hidden Characters", strip_inv_chars.strip_hidden_chars),
    ("Normalized Letters and Spaces", strip_inv_chars.normalize_letters),
    ("Restored Lookalike Letters", homoglyphs.restore_lookalikes),
    *_pattern_steps(strip_inv_chars.PATTERNS),
    ("Redacted PII (Emails, URLs, IPs)", pii_redactor.redact_pii),
    ("Removed Emojis", emoji_cleaner.remove_emojis),
    ("Redacted Profanity", profanity_filter.redact_profanity),
    *_pattern_steps(normalizator.PATTERNS),
    ("Collapsed Excessive Whitespace", whitespace_collapser.collapse_whitespace),
]


def build_changes_log(text):
    changes = []
    text = _apply(STEPS, text, changes)
    return text, changes
