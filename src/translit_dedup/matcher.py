"""Module 4: similarity scoring (FR-04).

Each candidate pair gets a score between 0 and 1 from a weighted combination of
field comparisons:

  * Jaro-Winkler similarity on each canonical name field (good for short names
    and spelling differences near the end of a name),
  * normalized Levenshtein similarity on the full canonical name,
  * agreement on date of birth, sex and locality.

SoftTFIDF (token-level similarity for long, reordered patronymic chains) is
planned for Unit 5 and will be added as one more weighted component.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz.distance import JaroWinkler, Levenshtein

from .normalizer import BirthDate

# Weights add up to 1.0. They are starting values, to be tuned on synthetic data.
WEIGHTS: dict[str, float] = {
    "given_name": 0.22,
    "father_name": 0.13,
    "family_name": 0.20,
    "full_name": 0.10,
    "dob": 0.25,
    "sex": 0.05,
    "locality": 0.05,
}


@dataclass(frozen=True)
class ScoredPair:
    id_a: str
    id_b: str
    score: float
    components: dict[str, float]


@lru_cache(maxsize=200_000)
def jaro_winkler(a: str, b: str) -> float:
    """Cached: common names repeat many times across a registry."""
    if not a or not b:
        return 0.0
    return JaroWinkler.similarity(a, b)


def levenshtein_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return Levenshtein.normalized_similarity(a, b)


def dob_similarity(a: BirthDate, b: BirthDate) -> float:
    """1.0 for the same full date; partial credit for year-only or near matches."""
    if a.year is None or b.year is None:
        return 0.5  # unknown: neither evidence for nor against
    if a.year == b.year:
        if a.month is None or b.month is None:
            return 0.85  # same year, one side only knows the year
        if (a.month, a.day) == (b.month, b.day):
            return 1.0
        if (a.month, a.day) == (b.day, b.month):
            return 0.8  # day and month swapped
        return 0.6
    if abs(a.year - b.year) == 1:
        return 0.4
    return 0.0


def compare(a: dict, b: dict) -> ScoredPair:
    """Score one pair of normalized records."""
    same_sex = a["n_sex"] == b["n_sex"]
    components = {
        "given_name": jaro_winkler(a["n_given_name"], b["n_given_name"]),
        "father_name": jaro_winkler(a["n_father_name"], b["n_father_name"]),
        "family_name": jaro_winkler(a["n_family_name"], b["n_family_name"]),
        "full_name": levenshtein_similarity(a["n_full_name"], b["n_full_name"]),
        "dob": dob_similarity(a["n_dob"], b["n_dob"]),
        "sex": 1.0 if same_sex else 0.0,
        "locality": 1.0 if a["n_locality"] and a["n_locality"] == b["n_locality"] else 0.0,
    }
    score = 0.0
    for name, weight in WEIGHTS.items():
        score += weight * components[name]
    if not same_sex:
        score *= 0.8  # a sex mismatch is strong evidence of two different people
    return ScoredPair(a["record_id"], b["record_id"], round(score, 4), components)


def score_pairs(pairs: set[tuple[str, str]], by_id_a: dict[str, dict],
                by_id_b: dict[str, dict]) -> list[ScoredPair]:
    """Score every candidate pair; highest scores first."""
    scored = [compare(by_id_a[ia], by_id_b[ib]) for ia, ib in pairs]
    return sorted(scored, key=lambda p: (-p.score, p.id_a, p.id_b))
