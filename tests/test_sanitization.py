"""
The sanitizer may only remove traces. Each case below is either a trace that
has to disappear or a piece of meaning that has to survive.
"""
import pytest

from text_sanitization.changes_log import build_changes_log


def clean(text):
    return build_changes_log(text)[0]


@pytest.mark.parametrize("text", [
    "Add ½ cup and ride 3¼ miles.",
    "10² = 100 and H₂O at 5™",
    "The ﬁrst".replace("ﬁ", "fi"),
    "if a<b then c, and x > y",
    "Use List<String> or Map<K, V> here",
    "if a <b and c> d",
    "call my_var_name and __init__ now",
    "2 * 3 * 4 = 24, 2*3*4 and 2**3",
    "p < 0.05* and p < 0.01**",
    "a #hashtag and C# code",
    "ceiling ⌈x⌉ and floor ⌊x⌋, A ↔ B, © 2024",
    "𠮷野家",
    "می\u200cخواهم",          # the non-joiner is part of Persian spelling
    "- one\n- two\n1. three",
    "the `s' of the third person and `Irrationality' in law",
    "Moby Dick by Herman Melville",
    "sports such as cock-fighting",
    "version 1.2.3.4 of the driver, section 4.1.2.3",
    "https://doi.org/10.1126/sciadv.adt3813",
    "you ******* and ****-fighting",
    "Това е изречение на български.",
    "Αυτό είναι ελληνικό.",
])
def test_meaning_survives(text):
    assert clean(text) == text


@pytest.mark.parametrize("text, expected", [
    # hidden characters
    ("a\u200bb\u2060c\u00add\u200ee\u2066f\u2069g\ufe0fh\u180ei\ufeffj", "abcdefghij"),
    ("no\u00a0break\u202fspace", "no break space"),
    ("tag\U000e0041\U000e0042ged", "tagged"),
    ("smuggled\U000e0110\U000e0125 bytes", "smuggled bytes"),
    ("bell\x07 null\x00", "bell null"),
    ("*\u200b*bold*\u200b* and co&shy;operate", "bold and cooperate"),
    # lookalike letters
    ("\u0430pple p\u0430yp\u0430l", "apple paypal"),
    ("\u0397ell\u03bf", "Hello"),
    ("this is \u0430 test", "this is a test"),
    ("Б\u044aлг\u0061рия", "България"),
    # styled letters used as fake formatting
    ("𝐛𝐨𝐥𝐝 and ｆｕｌｌ", "bold and full"),
    ("ﬁrst", "first"),
    # HTML
    ("<p>One <b>bo</b>ld, <i>word</i>.</p><p>Two</p>", "One bold, word.\n\nTwo"),
    ("a<br>b", "a\nb"),
    ("<script>evil()</script>x<!-- note -->y", "xy"),
    ('<a href="https://x.y" class=\'k\'>link</a>', "link"),
    ("Q&amp;A &lt;b&gt;", "Q&A <b>"),
    ("<p>if a<b then c</p>", "if a<b then c"),
    # Markdown
    ("## Heading ##", "Heading"),
    ("**bold** *it* ***both*** _u_ ~~gone~~", "bold it both u gone"),
    ("**a** and **b**", "a and b"),
    ("Run:\n```python\nx = my_var * 2 ** n  # <div>\n```\nend", "Run:\nx = my_var * 2 ** n # <div>\nend"),
    ("use `__init__` and `<b>`", "use __init__ and <b>"),
    ("[text](https://a.b/c_(d)) ![alt](i.png)", "text alt"),
    ("* one\n* two", "- one\n- two"),
    ("> quoted\n\n---\n\nnext", "quoted\n\nnext"),
    (r"2 \* 3", "2 * 3"),
    # punctuation
    ("by institutions—not by people", "by institutions - not by people"),
    ("one — two", "one - two"),
    ("— Здравей", "- Здравей"),
    ("“A”—“B”", '"A" - "B"'),
    ("“Wait—” he said", '"Wait -" he said'),
    ("1990–2000", "1990-2000"),
    ("„тест“ “quote” it’s…", '"тест" "quote" it\'s...'),
    # emoji
    ("Launch 🚀 now ✅ 👩\u200d💻 🇧🇬 👍🏽 ❤\ufe0f", "Launch now"),
    # personal data
    ("Mail a.b@c.org, see https://x.org/a?b=1. Host 192.168.0.1.", "Mail [EMAIL], see [URL]. Host [IP]."),
    ("(www.example.com/x)", "([URL])"),
    ("this shit", "this ****"),
    ("```\ncut off code", "cut off code"),
    # double-encoded text
    ("donâ€™t", "don't"),
])
def test_trace_is_removed(text, expected):
    assert clean(text) == expected


@pytest.mark.parametrize("text", ["The river rose.", "Реката придойде."])
def test_c2pa_manifest_in_the_text_is_removed(text):
    """C2PA hides a signed record of origin after U+FEFF, one variation selector per byte."""
    manifest = b"C2PATXT\0" + bytes(range(256))
    hidden = "\ufeff" + "".join(chr(0xFE00 + b if b < 16 else 0xE0100 + b - 16) for b in manifest)
    assert clean(text + hidden) == text


def test_cleaning_twice_changes_nothing_more():
    text = "## A\n\n**b** \u200b c—d <p>e</p> ½ \u0430pple 🚀"
    once = clean(text)
    assert clean(once) == once


def test_log_names_each_step_and_counts_characters():
    _, changes = build_changes_log("a\u200bb\u200bc — d")
    descriptions = [c.description for c in changes]
    assert "Removed Hidden Characters (2 occurrences)" in descriptions
    assert "Replaced Em Dashes (1 occurrences)" in descriptions


def test_nothing_to_clean_gives_an_empty_log():
    assert build_changes_log("Plain text.") == ("Plain text.", [])


BULGARIAN = 'Веднага след като Ангел и Румен Радев се върнаха, "Труд" писа: №1 е 2,5 млн. Александър Пушкин чете.'


@pytest.mark.parametrize("wrong", [
    BULGARIAN.encode("cp1251").decode("latin-1"),
    BULGARIAN.encode("cp1251").decode("cp1252"),
    "".join(bytes([b]).decode("cp1252", errors="ignore") or chr(b) for b in BULGARIAN.encode("utf-8")),
], ids=["windows-1251 as latin-1", "windows-1251 as windows-1252", "utf-8 as windows-1252"])
def test_bulgarian_read_with_the_wrong_encoding_is_repaired(wrong):
    assert wrong != BULGARIAN
    assert build_changes_log(wrong)[0] == BULGARIAN


@pytest.mark.parametrize("text", ["Où est-il né, à Orléans ? Été déjà passé.", "Þá mælti Óðinn: á þú ást?", BULGARIAN])
def test_real_accented_letters_stay(text):
    import strip_inv_chars
    assert strip_inv_chars.restore_cyrillic(text) == text == strip_inv_chars.validate_and_fix_encoding(text)
