import json

import pytest

from translit_dedup import audit
from translit_dedup.adjudicator import route, write_audit_log
from translit_dedup.matcher import ScoredPair

pytestmark = pytest.mark.unit


def pair(a, b, score):
    return ScoredPair(a, b, score, {})


def test_three_zones():
    routing = route([pair("A1", "B1", 0.97), pair("A2", "B2", 0.80), pair("A3", "B3", 0.40)])
    assert [p.id_a for p in routing.matches] == ["A1"]
    assert [p.id_a for p in routing.review] == ["A2"]
    assert [p.id_a for p in routing.non_matches] == ["A3"]


def test_one_to_one_matching_keeps_the_best_pair():
    routing = route([pair("A1", "B1", 0.95), pair("A1", "B2", 0.99)])
    assert [(p.id_a, p.id_b) for p in routing.matches] == [("A1", "B2")]
    assert routing.non_matches[0].id_b == "B1"


def test_invalid_thresholds_rejected():
    with pytest.raises(ValueError):
        route([], upper=0.5, lower=0.9)


def test_audit_log_is_append_only_and_has_no_names(tmp_path):
    log = tmp_path / "audit.jsonl"
    routing = route([pair("A1", "B1", 0.97), pair("A2", "B2", 0.80)])
    assert write_audit_log(routing, log, "run1") == 2
    write_audit_log(routing, log, "run2")
    entries = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(entries) == 4
    assert set(entries[0]) == {"run", "time", "decision", "id_a", "id_b", "score",
                               "prev", "hash"}                  # IDs and scores, no names
    assert entries[2]["prev"] == entries[1]["hash"]             # run2 continues the chain
    assert audit.verify(log).ok


@pytest.mark.parametrize("score, zone", [
    (0.92, "matches"), (0.9199, "review"),          # upper threshold is inclusive
    (0.75, "review"), (0.7499, "non_matches"),      # lower threshold is inclusive
])
def test_threshold_boundaries(score, zone):
    routing = route([pair("A1", "B1", score)])
    assert [p.score for p in getattr(routing, zone)] == [score]
