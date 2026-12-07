"""Module 2: Arabic-to-Latin transliteration normalizer (FR-02).

Different registration clerks write the same Arabic name in Latin script in
different ways (Mohammed / Muhammad / Mohamed, Al-Hassan / El Hassan). This module
applies a small set of general spelling rules so that such variants collapse to
one canonical form *before* blocking and scoring.

The rules are deliberately general (vowel and prefix patterns), not a lookup
table of known names. Some variants are therefore not fully collapsed
(e.g. Khaled / Khalid); the similarity scorer in matcher.py handles what is left.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Ordered spelling rules applied to each name token after prefix handling.
# Each entry is (regex pattern, replacement, short explanation).
SPELLING_RULES: list[tuple[str, str, str]] = [
    (r"ch", "sh", "French-style 'ch' (Aicha) -> 'sh' (Aisha)"),
    (r"ph", "f", "'ph' -> 'f'"),
    (r"q", "k", "qaf written as 'q' or 'k' (Qassem / Kassem)"),
    (r"^g(?!h)", "j", "Egyptian-style 'g' for jim (Gamal / Jamal)"),
    (r"ou", "u", "'ou' -> 'u' (Youssef, Moustafa, Nour)"),
    (r"oo", "u", "'oo' -> 'u' (Noor, Mahmood)"),
    (r"ee", "i", "'ee' -> 'i' (Darweesh, Shaheen)"),
    (r"ei", "ai", "'ei' -> 'ai' (Hussein, Zeinab, Leila)"),
    (r"ey", "ai", "'ey' -> 'ai'"),
    (r"ay", "ai", "'ay' -> 'ai' (Layla, Zaynab, Aysha)"),
    (r"ah$", "a", "final 'ah' -> 'a' (Fatimah, Khadijah)"),
    (r"^e", "i", "initial 'e' -> 'i' (Ebrahim)"),
    (r"o", "u", "short vowel 'o' -> 'u' (Omar / Umar, Mohamed)"),
    (r"e", "a", "short vowel 'e' -> 'a' (Ahmed / Ahmad)"),
    (r"(?<=[^aeiou])y$", "i", "final 'y' after a consonant -> 'i' (Aly)"),
    (r"(.)\1+", r"\1", "doubled letters -> single (Mohammed, Hassan)"),
]

# Separate article forms that precede a name: Al-, El-, and sun-letter forms (Ar-, As- ...).
ARTICLES = {"al", "el", "ul", "ar", "as", "ash", "at", "ad", "an", "az"}

_ABD_PATTERN = re.compile(r"\babd[\s-]*(?:al|el|ul)[\s-]*")


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _apply_spelling_rules(token: str) -> str:
    for pattern, replacement, _why in SPELLING_RULES:
        token = re.sub(pattern, replacement, token)
    return token


def normalize_name(raw: str | None, apply_rules: bool = True) -> str:
    """Return the canonical form of a name field.

    Steps: lower-case and strip accents; join 'Abd al-' forms into 'abdal';
    join a separate article (Al-, El-, Ar- ...) to the following word as 'al';
    treat a fused 'El' + consonant (Elsayed) the same way; then apply the
    spelling rules to every token.

    With apply_rules=False only basic cleaning is done; this is the
    "no normalization" baseline used by the evaluator for comparison.
    """
    if not raw:
        return ""
    text = _strip_accents(raw).lower().strip()
    text = re.sub(r"[^a-z\s-]", "", text)  # keep letters, spaces, hyphens
    if not apply_rules:
        return " ".join(re.split(r"[\s-]+", text)).strip()

    text = _ABD_PATTERN.sub("abdal", text)
    parts = [p for p in re.split(r"[\s-]+", text) if p]

    tokens: list[str] = []
    i = 0
    while i < len(parts):
        part = parts[i]
        if part in ARTICLES and i + 1 < len(parts):
            tokens.append("al" + parts[i + 1])  # Al-Hassan / El Hassan / Ar-Rashid -> alhassan
            i += 2
            continue
        if re.match(r"^el[^aeiou]", part) and len(part) > 4:
            part = "al" + part[2:]  # Elsayed -> alsayed (but not Elias)
        tokens.append(part)
        i += 1

    return " ".join(_apply_spelling_rules(t) for t in tokens)


def skeleton(name: str, length: int = 4) -> str:
    """Consonant skeleton used as a phonetic blocking key.

    Drops a leading 'al' article and all vowels after the first letter, then keeps
    the first `length` letters: 'alhasan' -> 'hsn', 'muhamad' -> 'mhmd'.
    """
    name = name.replace(" ", "")
    if name.startswith("al") and len(name) > 4:
        name = name[2:]
    if not name:
        return ""
    key = name[0] + re.sub(r"[aeiouy]", "", name[1:])
    return key[:length]


@dataclass(frozen=True)
class BirthDate:
    """A parsed date of birth. Unknown parts are None."""

    year: int | None
    month: int | None = None
    day: int | None = None


def parse_dob(raw: str | None) -> BirthDate:
    """Parse the date formats seen in partner exports.

    Accepts YYYY-MM-DD, DD/MM/YYYY and a bare YYYY. A date of 01/01 is treated
    as year-only, because many registrations record 1 January when only the
    birth year is known.
    """
    if not raw:
        return BirthDate(None)
    raw = raw.strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if m:
        year, month, day = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", raw)
        if m:
            day, month, year = int(m[1]), int(m[2]), int(m[3])
        elif re.fullmatch(r"\d{4}", raw):
            return BirthDate(int(raw))
        else:
            return BirthDate(None)
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return BirthDate(None)
    if day == 1 and month == 1:
        return BirthDate(year)  # placeholder date: keep the year only
    return BirthDate(year, month, day)


def normalize_record(record: dict[str, str], apply_rules: bool = True) -> dict:
    """Add canonical comparison fields to a validated record (raw fields are kept)."""
    out = dict(record)
    for field in ("given_name", "father_name", "family_name"):
        out[f"n_{field}"] = normalize_name(record.get(field), apply_rules)
    out["n_full_name"] = " ".join(out[f"n_{f}"] for f in ("given_name", "father_name",
                                                         "family_name"))
    out["n_dob"] = parse_dob(record.get("dob"))
    out["n_sex"] = (record.get("sex") or "").strip().upper()[:1]
    out["n_locality"] = (record.get("locality") or "").strip().lower()
    return out
