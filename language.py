"""Which of the two supported languages a text is in. The alphabet is enough to tell them apart."""
import re


def detect_language(text: str) -> str:
    """"bg" from a third of Cyrillic letters on, because Bulgarian texts are full of English terms and brands."""
    cyrillic, latin = len(re.findall(r"[\u0400-\u04ff]", text)), len(re.findall(r"[A-Za-z]", text))
    return "bg" if cyrillic and cyrillic >= (cyrillic + latin) / 3 else "en"
