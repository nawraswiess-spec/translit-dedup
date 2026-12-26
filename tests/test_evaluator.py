import pytest

from translit_dedup.adjudicator import Routing
from translit_dedup.evaluator import evaluate
from translit_dedup.matcher import ScoredPair

pytestmark = pytest.mark.unit


def sp(a, b, s=0.9):
    return ScoredPair(a, b, s, {})


def test_metrics_on_small_example():
    truth = {("A1", "B1"): "typo", ("A2", "B2"): "same_spelling", ("A3", "B3"): "typo"}
    routing = Routing(matches=[sp("A1", "B1"), sp("A4", "B4")], review=[sp("A2", "B2")])
    candidates = {("A1", "B1"), ("A2", "B2"), ("A4", "B4")}
    m = evaluate(truth, candidates, routing, {"A1", "A2", "A3", "A4"}, {"B1", "B2", "B3", "B4"})
    assert m.true_pairs == 3
    assert m.precision == 0.5
    assert round(m.recall, 4) == 0.3333
    assert m.true_pairs_in_review == 1
    assert round(m.blocking_recall, 4) == 0.6667
    assert m.recall_by_variant == {"same_spelling": 0.0, "typo": 0.5}


def test_quarantined_records_are_excluded_from_truth():
    truth = {("A1", "B1"): "typo", ("A2", "B2"): "typo"}
    m = evaluate(truth, set(), Routing(), {"A1"}, {"B1"})
    assert m.true_pairs == 1 and m.f1 == 0.0
