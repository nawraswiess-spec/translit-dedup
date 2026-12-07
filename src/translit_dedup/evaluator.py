"""Module 8: evaluator (FR-08).

Compares the pipeline's decisions with the generator's ground truth and reports:

  * blocking recall: share of true duplicate pairs that survived blocking,
  * precision, recall and F1 of the auto-matches,
  * how many true pairs landed in the human-review band,
  * recall per variant type (same spelling / spelling variant / typo), a first
    step toward the per-group error-parity checks planned for Unit 6.
"""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .adjudicator import Routing

Pair = tuple[str, str]


@dataclass
class Metrics:
    true_pairs: int
    blocking_recall: float
    precision: float
    recall: float
    f1: float
    review_pairs: int
    true_pairs_in_review: int
    recall_if_review_correct: float
    recall_by_variant: dict[str, float] = field(default_factory=dict)


def read_truth(path: str | Path) -> dict[Pair, str]:
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return {(r["id_a"], r["id_b"]): r.get("variant_type", "") for r in csv.DictReader(handle)}


def _safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def evaluate(truth: dict[Pair, str], candidates: set[Pair], routing: Routing,
             accepted_a: set[str], accepted_b: set[str]) -> Metrics:
    """Score the run. True pairs whose records were quarantined are left out,
    because no matcher could (or should) link a record that never passed the gate."""
    truth = {p: v for p, v in truth.items() if p[0] in accepted_a and p[1] in accepted_b}
    predicted = {(p.id_a, p.id_b) for p in routing.matches}
    in_review = {(p.id_a, p.id_b) for p in routing.review}

    tp = len(predicted & truth.keys())
    precision = _safe_div(tp, len(predicted))
    recall = _safe_div(tp, len(truth))
    f1 = _safe_div(2 * precision * recall, precision + recall)
    true_in_review = len(in_review & truth.keys())

    totals = Counter(truth.values())
    found = Counter(v for p, v in truth.items() if p in predicted)
    by_variant = {v: round(_safe_div(found[v], totals[v]), 3) for v in sorted(totals)}

    return Metrics(
        true_pairs=len(truth),
        blocking_recall=round(_safe_div(len(candidates & truth.keys()), len(truth)), 4),
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        review_pairs=len(in_review),
        true_pairs_in_review=true_in_review,
        recall_if_review_correct=round(_safe_div(tp + true_in_review, len(truth)), 4),
        recall_by_variant=by_variant,
    )
