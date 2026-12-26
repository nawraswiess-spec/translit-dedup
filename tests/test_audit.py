"""Unit tests for the hash-chained audit log (audit.py, FR-05)."""

import json

import pytest

from translit_dedup import audit

pytestmark = pytest.mark.unit


def entries(n, start=0):
    return [{"run": "r1", "decision": "review", "id_a": f"A-{i}", "id_b": f"B-{i}",
             "score": 0.8} for i in range(start, start + n)]


def lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def test_new_log_starts_from_genesis_and_chains(tmp_path):
    log = tmp_path / "audit.jsonl"
    assert audit.last_hash(log) == audit.GENESIS
    assert audit.append(log, entries(3)) == 3
    first, second, third = (json.loads(x) for x in lines(log))
    assert first["prev"] == audit.GENESIS
    assert second["prev"] == first["hash"] and third["prev"] == second["hash"]
    assert audit.last_hash(log) == third["hash"]


def test_later_appends_continue_the_same_chain(tmp_path):
    log = tmp_path / "audit.jsonl"
    audit.append(log, entries(2))
    audit.append(log, entries(2, start=2))
    check = audit.verify(log)
    assert check.ok and check.entries == 4


@pytest.mark.parametrize("change", ["edit", "delete", "swap"])
def test_any_change_to_earlier_lines_is_detected(tmp_path, change):
    log = tmp_path / "audit.jsonl"
    audit.append(log, entries(4))
    rows = lines(log)
    if change == "edit":
        entry = json.loads(rows[1])
        entry["score"] = 0.99                      # someone "improves" a score
        rows[1] = json.dumps(entry)
    elif change == "delete":
        del rows[1]                                # someone removes a decision
    else:
        rows[1], rows[2] = rows[2], rows[1]        # someone reorders decisions
    log.write_text("\n".join(rows) + "\n", encoding="utf-8")
    check = audit.verify(log)
    assert not check.ok
    assert check.first_bad_line == 2
    assert check.entries == 1


def test_broken_json_is_reported(tmp_path):
    log = tmp_path / "audit.jsonl"
    audit.append(log, entries(1))
    with log.open("a", encoding="utf-8") as handle:
        handle.write("{not json\n")
    check = audit.verify(log)
    assert not check.ok and check.reason == "line is not valid JSON"


def test_log_from_older_version_is_refused(tmp_path):
    log = tmp_path / "audit.jsonl"
    log.write_text(json.dumps({"run": "old", "decision": "review"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="older version"):
        audit.append(log, entries(1))


def test_empty_log_verifies(tmp_path):
    log = tmp_path / "audit.jsonl"
    log.write_text("", encoding="utf-8")
    assert audit.last_hash(log) == audit.GENESIS
    assert audit.verify(log).as_dict() == {"ok": True, "entries": 0,
                                          "first_bad_line": None, "reason": ""}
