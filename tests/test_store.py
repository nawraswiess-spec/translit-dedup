"""Unit tests for the SQLite review store (store.py)."""

import csv

import pytest

from translit_dedup.store import FIELDS, AlreadyDecided, ReviewStore

pytestmark = pytest.mark.unit


@pytest.fixture
def queue_csv(tmp_path):
    path = tmp_path / "review_queue.csv"
    rows = [("A-1", "B-1", "0.9000", "Mohammed", "Ahmad", "Haddad"),
            ("A-2", "B-2", "0.8000", "Omar", "Samir", "Khalil"),
            ("A-3", "B-3", "0.7600", "Huda", "Ali", "Nasser")]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id_a", "id_b", "score"] + [f"a_{f}" for f in FIELDS]
                        + [f"b_{f}" for f in FIELDS])
        for id_a, id_b, score, given, father, family in rows:
            person = [given, father, family, "M", "1990-01-02", "Kilis"]
            writer.writerow([id_a, id_b, score] + person + person)
    return path


@pytest.fixture
def store(tmp_path, queue_csv):
    s = ReviewStore(tmp_path / "review.db")
    s.load_queue(queue_csv)
    yield s
    s.close()


def test_loading_twice_adds_nothing(store, queue_csv):
    assert store.stats()["total"] == 3
    assert store.load_queue(queue_csv) == 0          # restart-safe


def test_pairs_come_in_queue_order_and_decisions_are_saved(store):
    first = store.next_pending()
    assert first["id_a"] == "A-1" and first["record_a"]["given_name"] == "Mohammed"
    saved = store.decide(first["pair_id"], "match", 6.234)
    assert saved["decision"] == "match" and saved["seconds"] == 6.23
    assert store.next_pending()["id_a"] == "A-2"
    assert store.confirmed() == [("A-1", "B-1", 0.9)]


def test_decisions_are_final_and_validated(store):
    pair_id = store.next_pending()["pair_id"]
    store.decide(pair_id, "not_match", 3)
    with pytest.raises(AlreadyDecided):
        store.decide(pair_id, "match", 3)
    with pytest.raises(KeyError):
        store.decide(999, "match", 3)
    with pytest.raises(ValueError):
        store.decide(pair_id + 1, "maybe", 3)


def test_stats_report_timing_and_reviewer_agreement(store):
    assert store.stats()["mean_seconds"] is None
    truth = {("A-1", "B-1"): "same_spelling", ("A-2", "B-2"): "typo"}
    store.decide(1, "match", 4)          # correct
    store.decide(2, "not_match", 8)      # wrong: a missed duplicate
    store.decide(3, "match", 6)          # wrong: a false merge
    s = store.stats(truth)
    assert (s["decided"], s["pending"], s["confirmed_matches"]) == (3, 0, 2)
    assert s["mean_seconds"] == 6 and s["median_seconds"] == 6
    assert s["reviewer_accuracy"] == pytest.approx(1 / 3, abs=1e-4)
    assert (s["false_merges"], s["missed_duplicates"]) == (1, 1)
    assert store.next_pending() is None
