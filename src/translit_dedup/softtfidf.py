"""SoftTFIDF token-level name similarity (FR-04, Unit 5).

SoftTFIDF (Cohen, Ravikumar & Fienberg, 2003) compares two names token by token:

  * Each token gets a TF-IDF weight computed over both registries, so a token
    that almost everyone shares (such as "muhamad") counts for little, while a
    rare family name counts for a lot.
  * Two tokens count as the same when their Jaro-Winkler similarity is at least
    THETA, so small spelling differences inside a token are tolerated without
    adding hand-written transliteration rules.
  * Tokens are matched wherever they appear, so a name written in a different
    order, or with a missing father's name, still scores well.

The score is the weighted sum over close token pairs, averaged over both
directions so that similarity(a, b) == similarity(b, a), and capped at 1.0.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable

from .matcher import jaro_winkler

THETA = 0.9  # token similarity threshold used by Cohen et al. (2003)


def tokens(full_name: str) -> list[str]:
    """Split a canonical full name into tokens.

    A leading "al" article is dropped from longer tokens, as in the blocking key,
    so "alnajjar" and "najjar" become the same token.
    """
    out = []
    for token in full_name.split():
        if token.startswith("al") and len(token) > 4:
            token = token[2:]
        out.append(token)
    return out


class SoftTfIdf:
    """IDF statistics learned from a set of names, plus the SoftTFIDF score."""

    def __init__(self, names: Iterable[str], theta: float = THETA) -> None:
        self.theta = theta
        self.n_docs = 0
        self.doc_freq: Counter[str] = Counter()
        for name in names:
            self.n_docs += 1
            self.doc_freq.update(set(tokens(name)))
        self._vectors: dict[str, dict[str, float]] = {}

    def idf(self, token: str) -> float:
        """Smoothed inverse document frequency; an unseen token is treated as rare."""
        return math.log(1 + self.n_docs / self.doc_freq.get(token, 1))

    def vector(self, name: str) -> dict[str, float]:
        """Unit-length TF-IDF weights for the tokens of one name (cached)."""
        cached = self._vectors.get(name)
        if cached is not None:
            return cached
        counts = Counter(tokens(name))
        weights = {t: math.log(c + 1) * self.idf(t) for t, c in counts.items()}
        norm = math.sqrt(sum(w * w for w in weights.values()))
        vec = {t: w / norm for t, w in weights.items()} if norm else {}
        self._vectors[name] = vec
        return vec

    def _directed(self, vs: dict[str, float], vt: dict[str, float]) -> float:
        """Sum over tokens of S whose closest token in T is at least THETA similar."""
        total = 0.0
        for token, weight in vs.items():
            best, best_sim = None, 0.0
            for other in vt:
                sim = 1.0 if token == other else jaro_winkler(token, other)
                if sim > best_sim:
                    best, best_sim = other, sim
            if best is not None and best_sim >= self.theta:
                total += weight * vt[best] * best_sim
        return total

    def similarity(self, a: str, b: str) -> float:
        """Symmetric SoftTFIDF score between two canonical full names, from 0 to 1."""
        va, vb = self.vector(a), self.vector(b)
        if not va or not vb:
            return 0.0
        return min(1.0, (self._directed(va, vb) + self._directed(vb, va)) / 2)
