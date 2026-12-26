"""End-to-end test on synthetic data: checks the SRS targets at small scale."""

import pytest

from translit_dedup import generator, pipeline
from translit_dedup.cli import main
from translit_dedup.evaluator import evaluate, read_truth

pytestmark = pytest.mark.integration


def test_generator_is_reproducible():
    a1, b1, t1 = generator.generate(n=200, seed=7)
    a2, b2, t2 = generator.generate(n=200, seed=7)
    assert a1 == a2 and b1 == b2 and t1 == t2
    assert len(t1) == 60


def test_pipeline_meets_targets_on_synthetic_data(tmp_path):
    path_a, path_b, path_truth = generator.write_dataset(tmp_path / "data", n=600, seed=3)
    result = pipeline.run(path_a, path_b, tmp_path / "out")
    accepted_a = {r["record_id"] for r in result.ingest_a.accepted}
    accepted_b = {r["record_id"] for r in result.ingest_b.accepted}
    m = evaluate(read_truth(path_truth), result.blocking.pairs, result.routing,
                 accepted_a, accepted_b)
    assert result.ingest_a.quarantined and result.ingest_b.quarantined
    assert result.blocking.reduction_ratio >= 0.90      # Unit 2 goal: avoid >= 90% of pairs
    assert m.blocking_recall >= 0.98                    # NFR-04
    assert m.f1 >= 0.90                                 # Unit 2 goal: F1 >= 0.90
    for name in ("quarantine.csv", "matches.csv", "review_queue.csv", "audit_log.jsonl"):
        assert (tmp_path / "out" / name).exists()
    assert "given_name" not in (tmp_path / "out" / "matches.csv").read_text()


def test_normalizer_beats_baseline(tmp_path):
    path_a, path_b, path_truth = generator.write_dataset(tmp_path / "data", n=600, seed=11)
    truth = read_truth(path_truth)
    scores = {}
    for apply_rules in (False, True):
        r = pipeline.run(path_a, path_b, tmp_path / str(apply_rules), apply_rules=apply_rules)
        m = evaluate(truth, r.blocking.pairs, r.routing,
                     {x["record_id"] for x in r.ingest_a.accepted},
                     {x["record_id"] for x in r.ingest_b.accepted})
        scores[apply_rules] = m.recall
    assert scores[True] > scores[False]


def test_cli_demo_and_run(tmp_path, capsys):
    assert main(["demo", "--n", "200", "--out", str(tmp_path), "--compare"]) == 0
    out = capsys.readouterr().out
    assert "Baseline" in out and "auto-match F1" in out and "SoftTFIDF" in out
    assert main(["demo", "--n", "200", "--out", str(tmp_path / "lev"), "--no-softtfidf"]) == 0
    assert "Levenshtein only" in capsys.readouterr().out
    data = tmp_path / "data"
    assert main(["run", str(data / "registry_a.csv"), str(data / "registry_b.csv"),
                 "--out", str(tmp_path / "run"), "--truth", str(data / "truth.csv")]) == 0
    assert main(["run", "missing_a.csv", "missing_b.csv", "--out", str(tmp_path / "x")]) == 1


def test_softtfidf_does_not_lower_f1(tmp_path):
    """Regression test for the Unit 5 finding that SoftTFIDF alone lowered recall."""
    path_a, path_b, path_truth = generator.write_dataset(tmp_path / "data", n=600, seed=3)
    truth = read_truth(path_truth)
    f1 = {}
    for use_soft in (False, True):
        r = pipeline.run(path_a, path_b, tmp_path / str(use_soft), use_softtfidf=use_soft)
        f1[use_soft] = evaluate(truth, r.blocking.pairs, r.routing,
                                {x["record_id"] for x in r.ingest_a.accepted},
                                {x["record_id"] for x in r.ingest_b.accepted}).f1
    assert f1[True] >= f1[False]


@pytest.mark.slow
def test_nfr01_ten_thousand_records_in_under_60_seconds(tmp_path):
    """NFR-01 performance test. Slow, so it runs only on request: pytest -m slow"""
    path_a, path_b, _ = generator.write_dataset(tmp_path / "data", n=10_000, seed=42)
    result = pipeline.run(path_a, path_b, tmp_path / "out")
    assert result.seconds < 60
