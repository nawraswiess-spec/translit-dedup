"""Tests for the Unit 6 evaluation harness (bench.py) and the new CLI commands."""

import csv

import pytest

from translit_dedup import bench
from translit_dedup.cli import main

pytestmark = pytest.mark.integration


def test_peak_memory_is_reported():
    peak = bench.peak_memory_mb()
    assert peak is None or peak > 1


def test_measure_returns_accuracy_runtime_and_memory(tmp_path):
    row = bench.measure(300, 42, tmp_path)
    assert row["combined_records"] == 600
    assert row["seconds"] > 0 and row["records_per_second"] > 0
    assert 0 <= row["f1"] <= 1 and row["blocking_recall"] >= 0.9


def test_bench_runs_sizes_smallest_first_in_this_process(tmp_path):
    rows = bench.bench((300, 200), seed=1, out_dir=tmp_path)
    assert [r["records_a"] for r in rows] == [200, 300]
    with (tmp_path / "bench.csv").open() as handle:
        assert [r["records_a"] for r in csv.DictReader(handle)] == ["200", "300"]


def test_bench_can_isolate_each_size_in_its_own_process(tmp_path):
    rows = bench.bench((200,), seed=1, out_dir=tmp_path, isolate=True)
    assert rows[0]["records_a"] == 200 and rows[0]["seconds"] > 0


def test_calibration_grid(tmp_path):
    rows = bench.calibrate(n=300, seed=7, out_dir=tmp_path, uppers=(0.90, 0.92),
                           lowers=(0.75, 0.95))
    assert {(r["upper"], r["lower"]) for r in rows} == {(0.90, 0.75), (0.92, 0.75)}
    loose, strict = rows
    assert loose["review_pairs"] <= strict["review_pairs"]   # a higher upper sends more to review
    assert (tmp_path / "calibration.csv").exists()


def test_cli_bench_calibrate_and_verify(tmp_path, capsys):
    assert main(["bench", "--sizes", "200", "--out", str(tmp_path / "b")]) == 0
    out = capsys.readouterr().out
    assert "peak MB" in out and "one after another" in out
    assert main(["calibrate", "--n", "300", "--out", str(tmp_path / "c")]) == 0
    assert "Highest F1" in capsys.readouterr().out
    log = tmp_path / "b" / "n200" / "run" / "audit_log.jsonl"
    assert main(["verify-log", str(log)]) == 0
    assert "intact" in capsys.readouterr().out
    log.write_text(log.read_text().replace('"score": 0.', '"score": 1.', 1))
    assert main(["verify-log", str(log)]) == 1
    assert "ALTERED at line" in capsys.readouterr().out


def test_cli_rejects_bad_settings(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TRANSLIT_DEDUP_HOST", "0.0.0.0")
    assert main(["demo", "--n", "200", "--out", str(tmp_path)]) == 1
    assert "loopback" in capsys.readouterr().err


def test_cli_writes_pseudonymized_matches_when_a_key_is_set(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TRANSLIT_DEDUP_PSEUDONYM_KEY", "field-office-key-0123456789")
    assert main(["demo", "--n", "200", "--out", str(tmp_path), "--upper", "0.9"]) == 0
    out = capsys.readouterr().out
    assert "auto-match >= 0.9," in out and "keyed pseudonyms" in out
    shared = (tmp_path / "normalized" / "matches_pseudonymized.csv").read_text()
    assert "A-0" not in shared and "P-" in shared


def test_help_lists_only_public_commands(capsys):
    import pytest

    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "review-stats" in out and "calibrate" in out
    assert "bench-one" not in out and "SUPPRESS" not in out
