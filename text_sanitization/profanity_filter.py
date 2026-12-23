"""
Profanity Filter module.

This module provides functionality to censor profane words.
It uses a predefined list of words and replaces them with dynamic asterisks (***).
"""
import re

_PROFANITY_LIST = {
    "fuck", "shit", "bitch", "asshole", "cunt", "faggot", "nigger", "dick", "pussy", "cock", "bastard", "slut"
}

_PROFANITY_REGEX = re.compile(
    r'\b(' + '|'.join(re.escape(word) for word in _PROFANITY_LIST) + r')\b',
    flags=re.IGNORECASE
)

# words that are also names or ordinary English: "Moby Dick", "cock-fighting", "Dick said"
_ALSO_A_NAME = {"dick"}
_ORDINARY_COMPOUND = re.compile(r'-(?:fight|crow|pheasant)', re.IGNORECASE)


def redact_profanity(text: str) -> str:

    if not text:
        return ""
        
    def replace(match):
        word = match.group(0)
        if word.lower() in _ALSO_A_NAME and word.istitle():
            return word
        if word.lower() == "cock" and _ORDINARY_COMPOUND.match(text, match.end()):
            return word
        return "*" * len(word)
        
    return _PROFANITY_REGEX.sub(replace, text)
