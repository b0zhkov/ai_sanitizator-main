"""
The strip invisible characters file's main purpose is to sanitize the text by:
1. removing characters that take part in the text but are never drawn,
2. turning exotic spaces and styled letters into the plain characters they imitate,
3. repairing text that was decoded with the wrong encoding.

Why this matters for detection: detectors read tokens, not glyphs, so a single
invisible character changes their input while the reader sees nothing
(Boucher et al. 2022, "Bad Characters"). In the RAID benchmark (Dugan et al. 2024)
zero-width spaces push some detectors to flag everything and others to flag nothing.
Any score computed before this step is therefore unreliable.

Why not NFKC: it also rewrites characters that carry meaning ("½" becomes "1/2" with a
special slash, "10²" becomes "102"). Unicode's own report on normalization, UAX #15, warns
against applying it blindly to arbitrary text, so only the safe ranges are converted here.
"""
import re
import unicodedata

# Scripts whose spelling needs joiners (ZWJ / ZWNJ): Hebrew to Arabic, and the Indic block
_NEEDS_JOINERS = r'\u0590-\u08FF\u0900-\u0DFF\uFB1D-\uFDFF\uFE70-\uFEFC'
_IDEOGRAPHS = r'\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\U00020000-\U0003FFFF'

_HIDDEN = re.compile(
    rf'(?<![{_NEEDS_JOINERS}])[\u200C\u200D]'      # joiners outside those scripts
    rf'|(?<![{_IDEOGRAPHS}])[\uFE00-\uFE0F\U000E0100-\U000E01EF]'  # variation selectors
    r'|[\u00AD\u034F\u180B-\u180E\u200B\u2060-\u2064\u206A-\u206F\uFEFF]'
    r'|[\u202A-\u202E\u2066-\u2069]'               # direction embeddings, overrides, isolates
    r'|[\u2800\u3164\uFFA0\uFFF9-\uFFFB]'          # blanks that pose as letters
    r'|[\U000E0000-\U000E007F]'                    # tag characters
    r'|[\x00-\x08\x0E-\x1B\x7F-\x84\x86-\x9F]'     # control codes that are not whitespace
)
# left/right marks are legitimate next to right-to-left text and a trace anywhere else
_DIRECTION_MARKS = re.compile(r'[\u200E\u200F\u061C]')
_RIGHT_TO_LEFT = re.compile(r'[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFC]')

_EXOTIC_SPACES = re.compile(r'[\u00A0\u1680\u2000-\u200A\u202F\u205F\u3000]')
# ligatures, fullwidth ASCII and "mathematical" letters used as fake bold or italics
_STYLED_LETTERS = re.compile(r'[\uFB00-\uFB06\uFF01-\uFF5E\U0001D400-\U0001D7FF]')

TRAILING_WHITESPACE = re.compile(r'(?<!\s)\s+$')
INLINE_STYLES = re.compile(r'style=["\'][^"\']*["\']')

# (name shown in the change log, pattern, replacement)
PATTERNS = [
    ("Removed Inline Styles", INLINE_STYLES, ''),
    ("Trimmed Trailing Whitespace", TRAILING_WHITESPACE, ''),
]


def strip_hidden_chars(text: str) -> tuple[str, int]:
    """Return the text without undrawn characters and how many were removed."""
    text, count = _HIDDEN.subn('', text)
    if not _RIGHT_TO_LEFT.search(text):
        text, marks = _DIRECTION_MARKS.subn('', text)
        count += marks
    return text, count


def normalize_letters(text: str) -> str:
    """Plain spaces and plain letters, leaving fractions, powers and symbols alone."""
    text = unicodedata.normalize('NFC', text)
    text = _EXOTIC_SPACES.sub(' ', text)
    return _STYLED_LETTERS.sub(lambda m: unicodedata.normalize('NFKC', m.group()), text)


def restore_cyrillic(text: str) -> str:
    """
    Turns "Âåäíàãà" back into "Веднага".

    Old Bulgarian pages and files use the Windows-1251 encoding. Read as Western European, every Cyrillic
    letter becomes an accented Latin one. No language is written mostly in accented letters, so a text
    with more than half of them is one of these.
    """
    accented = len(re.findall(r'[\u00C0-\u00FF]', text))
    if accented <= sum(c.isalpha() for c in text) / 2:
        return text
    return re.sub(r'[\u00A0-\u00FF]+', lambda m: m.group().encode('latin-1').decode('cp1251'), text)


def validate_and_fix_encoding(text: str) -> str:
    if not text:
        return ""

    # try common Windows codepages — if re-encoding produces shorter text, the original had junk bytes
    for encoding in ('cp1252', 'cp1251'):
        try:
            # cp1252 leaves five bytes without a letter; programs pass them through, and Cyrillic needs them
            fixed = b''.join(c.encode('latin-1' if c in '\x81\x8d\x8f\x90\x9d' else encoding) for c in text).decode('utf-8')
            if len(fixed) < len(text):
                return fixed
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue

    return text
