"""Module 3: multi-pass blocking (FR-03, NFR-01, NFR-04).

Comparing every record in registry A with every record in registry B grows as
O(n^2): two registries of 10,000 records give 100 million pairs. Blocking only
compares records that share a cheap key. Several passes with different keys are
combined (union), so a pair missed by one key can still be caught by another.

Passes:
  1. family-name skeleton + first letter of the given name
     (catches spelling variants of the family name)
  2. given-name prefix + birth year within +/- 2 years
  3. given-name skeleton + father-name skeleton (catches wrong or missing birth dates)
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .normalizer import skeleton

YEAR_WINDOW = 2

Pair = tuple[str, str]


@dataclass
class BlockingResult:
    pairs: set[Pair]
    possible_pairs: int
    pairs_per_pass: dict[str, int]

    @property
    def reduction_ratio(self) -> float:
        """Share of all-pairs comparisons avoided (1.0 = none needed)."""
        if self.possible_pairs == 0:
            return 1.0
        return 1 - len(self.pairs) / self.possible_pairs


def _family_key(r: dict) -> str:
    return skeleton(r["n_family_name"]) + "|" + r["n_given_name"][:1]


def _given_prefix_key(r: dict) -> str:
    return r["n_given_name"].replace(" ", "")[:3]


def _given_father_key(r: dict) -> str:
    return skeleton(r["n_given_name"], 3) + "|" + skeleton(r["n_father_name"], 3)


# Passes that use a single exact key. The prefix + year-window pass is handled
# separately in _prefix_year_pass because its key depends on a range of years.
KEY_PASSES: list[tuple[str, Callable[[dict], str]]] = [
    ("family_skeleton+given_initial", _family_key),
    ("given+father_skeleton", _given_father_key),
]


def _index(records: Iterable[dict], key_fn: Callable[[dict], str]) -> dict[str, list[dict]]:
    index: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        key = key_fn(r)
        if key:
            index[key].append(r)
    return index


def block(records_a: list[dict], records_b: list[dict]) -> BlockingResult:
    """Return candidate pairs (record_id_a, record_id_b) across the two registries."""
    candidates: set[Pair] = set()
    per_pass: dict[str, int] = {}
    for name, key_fn in KEY_PASSES:
        index_b = _index(records_b, key_fn)
        found = {(a["record_id"], b["record_id"])
                 for a in records_a for b in index_b.get(key_fn(a), [])}
        per_pass[name] = len(found)
        candidates |= found
    found = _prefix_year_pass(records_a, records_b)
    per_pass["given_prefix+year_window"] = len(found)
    candidates |= found
    return BlockingResult(candidates, len(records_a) * len(records_b), per_pass)


def _prefix_year_pass(records_a: list[dict], records_b: list[dict]) -> set[Pair]:
    """Given-name prefix + birth year within +/- YEAR_WINDOW, without comparing every
    record in a prefix block: B is indexed by (prefix, year) and A looks up each year
    in its window. Records with an unknown year are compared on the prefix alone."""
    by_prefix_year: dict[tuple[str, int], list[dict]] = defaultdict(list)
    by_prefix: dict[str, list[dict]] = defaultdict(list)
    unknown_year: dict[str, list[dict]] = defaultdict(list)
    for b in records_b:
        prefix = _given_prefix_key(b)
        if not prefix:
            continue
        by_prefix[prefix].append(b)
        if b["n_dob"].year is None:
            unknown_year[prefix].append(b)
        else:
            by_prefix_year[(prefix, b["n_dob"].year)].append(b)
    found: set[Pair] = set()
    for a in records_a:
        prefix, year = _given_prefix_key(a), a["n_dob"].year
        if not prefix:
            continue
        if year is None:
            matches = by_prefix[prefix]
        else:
            matches = list(unknown_year[prefix])
            for y in range(year - YEAR_WINDOW, year + YEAR_WINDOW + 1):
                matches.extend(by_prefix_year.get((prefix, y), []))
        found.update((a["record_id"], b["record_id"]) for b in matches)
    return found
