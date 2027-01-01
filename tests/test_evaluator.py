import pytest

from translit_dedup.adjudicator import Routing
from translit_dedup.evaluator import evaluate, has_article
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


def test_false_positive_rate_and_parity_on_small_example():
    """FR-08 (Unit 7): one false positive (A4-B4) among the non-matching pairs."""
    truth = {("A1", "B1"): "typo", ("A2", "B2"): "same_spelling", ("A3", "B3"): "typo"}
    routing = Routing(matches=[sp("A1", "B1"), sp("A4", "B4")], review=[sp("A2", "B2")])
    candidates = {("A1", "B1"), ("A2", "B2"), ("A4", "B4"), ("A3", "B4"), ("A1", "B2")}
    records_a = [{"record_id": "A1", "family_name": "Al-Hassan"},
                 {"record_id": "A2", "family_name": "Darwish"},
                 {"record_id": "A3", "family_name": "Elsayed"},
                 {"record_id": "A4", "family_name": "Haddad"}]
    m = evaluate(truth, candidates, routing, {"A1", "A2", "A3", "A4"},
                 {"B1", "B2", "B3", "B4"}, records_a=records_a)
    assert m.false_positives == 1
    assert m.fpr_all == round(1 / (16 - 3), 9)          # 13 non-matching pairs in all
    assert m.fpr_candidates == round(1 / 3, 6)           # 3 non-matching pairs after blocking
    assert m.fpr_by_group == {"article": 0.0, "no_article": 1.0}
    assert m.fpr_gap == 1.0
    assert m.recall_gap == 0.5                           # typo 0.5 vs same_spelling 0.0
    assert m.objective2() == {"F1 >= 0.90": False, "FPR <= 1.0%": False,
                              "recall parity": False, "FPR parity": False}


def test_parity_is_not_measured_without_registry_records():
    m = evaluate({("A1", "B1"): "typo"}, {("A1", "B1")}, Routing(matches=[sp("A1", "B1")]),
                 {"A1"}, {"B1"})
    assert m.fpr_by_group == {} and m.fpr_gap is None
    assert m.objective2()["FPR parity"] is False


@pytest.mark.parametrize("family, expected", [
    ("Al-Hassan", True), ("El Sayed", True), ("Ar-Rashid", True), ("Alhassan", True),
    ("Elsayed", True), ("Halabi", False), ("Abu Bakr", False), ("Ali", False),
    ("Allam", False), ("Darwish", False),
])
def test_article_group(family, expected):
    assert has_article(family) is expected


def test_recall_by_variant_agrees_with_the_recall_gap():
    """v0.5.0 fix: recall per variant type was rounded to 0.1 point, so the console
    showed typo recall 94.70% next to a 5.26-point gap (true recall 94.74%)."""
    truth = {("A1", "B1"): "typo", ("A2", "B2"): "typo", ("A3", "B3"): "typo",
             ("A4", "B4"): "same_spelling"}
    routing = Routing(matches=[sp("A1", "B1"), sp("A2", "B2"), sp("A4", "B4")])
    m = evaluate(truth, set(truth), routing, {"A1", "A2", "A3", "A4"}, {"B1", "B2", "B3", "B4"})
    assert m.recall_by_variant == {"same_spelling": 1.0, "typo": 0.6667}
    gap = m.recall_by_variant["same_spelling"] - m.recall_by_variant["typo"]
    assert round(gap, 4) == m.recall_gap
