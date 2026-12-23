"""
PII Redactor module.

Redacts Personally Identifiable Information (PII) — email addresses,
URLs, and IP addresses — using regex patterns.

This avoids loading the spacy NLP model for what is essentially
pattern matching, keeping the "clean" action spacy-free.
"""
import re

_EMAIL_RE = re.compile(
    r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b'
)

# the last character may not be punctuation, which belongs to the sentence around the link
_URL_RE = re.compile(
    r'(?:https?://|www\.(?=[A-Za-z0-9.\-]+\.[A-Za-z]{2,}))\S*[^\s.,;:!?()\[\]{}<>"\'\u201c\u201d\u2018\u2019]/?'
)
# a DOI points to a publication, not to a person, and a source without it is incomplete
_DOI_RE = re.compile(r'https?://(?:dx\.)?doi\.org/', re.IGNORECASE)

_IPV4_RE = re.compile(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\.?\w)')
_VERSION_BEFORE = re.compile(r'(?:\b(?:version|ver\.?|release|build|section|sec\.?|chapter|clause)|§)\s*$', re.IGNORECASE)


def _replace_url(match: re.Match) -> str:
    return match.group() if _DOI_RE.match(match.group()) else "[URL]"


def _replace_ip(match: re.Match) -> str:
    """Replace valid IPv4 addresses, but not version or section numbers like "version 1.2.3.4"."""
    if any(int(part) > 255 for part in match.group().split('.')):
        return match.group()
    if _VERSION_BEFORE.search(match.string[max(0, match.start() - 12):match.start()]):
        return match.group()
    return "[IP]"


def redact_pii(text: str) -> str:
    """Redact emails, URLs, and IPs from *text*, returning the cleaned string."""
    if not text:
        return ""

    text = _EMAIL_RE.sub("[EMAIL]", text)
    text = _URL_RE.sub(_replace_url, text)
    text = _IPV4_RE.sub(_replace_ip, text)

    return text
