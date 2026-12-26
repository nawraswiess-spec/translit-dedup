"""Module 8: evaluator (FR-08).

Compares the pipeline's decisions with the generator's ground truth and reports:

  * blocking recall: share of true duplicate pairs that survived blocking,
  * precision, recall and F1 of the auto-matches,
  * how many true pairs landed in the human-review band,
  * recall per variant type (same spelling / spelling variant / typo),
  * since Unit 7 (FR-08, Unit 3 Objective 2): the false-positive rate and two
    parity checks.

False-positive rate (FPR) = auto-matches that are not true pairs, divided by the
non-matching pairs. It is reported twice:

  * fpr_all: over every non-matching pair of the two registries (the textbook
    definition; with millions of such pairs it is always tiny), and
  * fpr_candidates: over the non-matching pairs that survived blocking only, the
    pairs the matcher actually scored. This is the stricter and more useful figure.

Parity checks whether errors fall evenly on different kinds of names:

  * recall parity: auto-match recall per variant type; the gap is highest minus
    lowest. Every true pair has a variant type, so the groups come from the truth.
  * FPR parity: a false positive joins two different people, so it has no variant
    type. Pairs are grouped instead by a visible property of the name: whether the
    family name in registry A carries the Arabic article (Al-, El-, Ar-, Alhassan...)
    or not. The gap is the difference between the two groups' fpr_candidates.

The limits below are the acceptance limits recorded in docs/SRS.md (v0.3).
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from .adjudicator import Routing

if TYPE_CHECKING:  # imported for the type hint only, to avoid an import cycle
    from .pipeline import PipelineResult

Pair = tuple[str, str]

F1_TARGET = 0.90          # Unit 3 Objective 2
FPR_LIMIT = 0.01          # Unit 3 Objective 2: false-positive rate at most 1.0%
RECALL_GAP_LIMIT = 0.05   # recall parity: at most 5 percentage points between variant types
FPR_GAP_LIMIT = 0.01      # FPR parity: at most 1 percentage point between name groups

# A family name "with the article": Al-/El-/sun-letter forms written with a hyphen or
# space (Al-Hassan, El Sayed, Ar-Rashid) or joined to a name of four or more letters
# (Alhassan, Elsayed). Short names such as Ali or Allam are not counted.
_ARTICLE = re.compile(r"^(?:(?:al|el|ar|as|ash|ad|an|at|az)[\s-]|(?:al|el)(?=[a-z]{4,}$))",
                      re.IGNORECASE)


def has_article(family_name: str) -> bool:
    return bool(_ARTICLE.match(family_name.strip()))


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
    false_positives: int = 0
    fpr_all: float = 0.0
    fpr_candidates: float = 0.0
    recall_gap: float | None = None
    fpr_by_group: dict[str, float] = field(default_factory=dict)
    fpr_gap: float | None = None

    def objective2(self) -> dict[str, bool]:
        """Pass/fail of each Unit 3 Objective 2 condition (parity needs the groups)."""
        return {
            "F1 >= 0.90": self.f1 >= F1_TARGET,
            "FPR <= 1.0%": max(self.fpr_all, self.fpr_candidates) <= FPR_LIMIT,
            "recall parity": self.recall_gap is not None
            and self.recall_gap <= RECALL_GAP_LIMIT,
            "FPR parity": self.fpr_gap is not None and self.fpr_gap <= FPR_GAP_LIMIT,
        }


def read_truth(path: str | Path) -> dict[Pair, str]:
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return {(r["id_a"], r["id_b"]): r.get("variant_type", "") for r in csv.DictReader(handle)}


def _safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def evaluate(truth: dict[Pair, str], candidates: set[Pair], routing: Routing,
             accepted_a: set[str], accepted_b: set[str],
             records_a: Iterable[dict] | None = None) -> Metrics:
    """Score the run. True pairs whose records were quarantined are left out,
    because no matcher could (or should) link a record that never passed the gate.

    records_a (the accepted rows of registry A) is needed only for FPR parity,
    which groups pairs by registry A's family name."""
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
    exact = {v: _safe_div(found[v], totals[v]) for v in sorted(totals)}
    by_variant = {v: round(r, 3) for v, r in exact.items()}

    false_pos = predicted - truth.keys()
    negatives_all = len(accepted_a) * len(accepted_b) - len(truth)
    # Count the non-matching candidate pairs in one pass, without copying the
    # candidate set: at 50,000 records it holds 4.3 million pairs.
    group: dict[str, str] = {}
    if records_a is not None:
        group = {r["record_id"]: "article" if has_article(r["family_name"]) else "no_article"
                 for r in records_a}
    negatives = Counter(group.get(p[0], "") for p in candidates if p not in truth)
    negatives_candidates = sum(negatives.values())

    fpr_by_group: dict[str, float] = {}
    if records_a is not None:
        errors = Counter(group.get(p[0], "") for p in false_pos)
        fpr_by_group = {name: round(_safe_div(errors[name], negatives[name]), 6)
                        for name in ("article", "no_article")}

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
        false_positives=len(false_pos),
        fpr_all=round(_safe_div(len(false_pos), negatives_all), 9),
        fpr_candidates=round(_safe_div(len(false_pos), negatives_candidates), 6),
        recall_gap=round(max(exact.values()) - min(exact.values()), 4) if exact else None,
        fpr_by_group=fpr_by_group,
        fpr_gap=(round(abs(fpr_by_group["article"] - fpr_by_group["no_article"]), 6)
                 if fpr_by_group else None),
    )


def evaluate_run(result: PipelineResult, truth: dict[Pair, str],
                 routing: Routing | None = None) -> Metrics:
    """Evaluate a pipeline result against the ground truth.

    The CLI, the benchmark and the tests all need the same accepted-ID sets and
    records; building them here, once, replaces four copies of that code (Unit 7
    refactoring). routing overrides result.routing, for threshold calibration."""
    return evaluate(truth, result.blocking.pairs, routing or result.routing,
                    {r["record_id"] for r in result.ingest_a.accepted},
                    {r["record_id"] for r in result.ingest_b.accepted},
                    records_a=result.ingest_a.accepted)
