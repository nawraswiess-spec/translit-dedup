"""Acceptance tests (Unit 7): one test per requirement in docs/SRS.md, plus Objective 2
of the Unit 3 report (section 1.3).

Each test is named after its requirement and checks the condition the SRS states, on
synthetic data, so that ``pytest -m acceptance -v`` reads as a requirements checklist.

* NFR-01 needs two 10,000-record registries. It is also marked slow, so the default
  ``pytest`` run skips it; ``pytest -m acceptance`` runs it.
* NFR-02 is a human measurement (seconds per review decision). The automated test
  checks that the system records and reports the time of every decision; the result
  of the timed review session is reported in the test summary report.
"""

import csv

import pytest
from fastapi.testclient import TestClient

from translit_dedup import audit, config, generator, pipeline
from translit_dedup.api import create_app
from translit_dedup.blocker import block
from translit_dedup.evaluator import evaluate, read_truth
from translit_dedup.ingestion import ingest_rows
from translit_dedup.matcher import compare
from translit_dedup.normalizer import normalize_name, normalize_record, parse_dob

pytestmark = pytest.mark.acceptance

TOKEN = "acceptance-session-token-0123456789"
AUTH = {"X-Session-Token": TOKEN}


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """One linkage run on 2 x 2,500 synthetic records: 5,000 combined, the lower end of
    the NFR-04 range and the same data as the 5,000-record row of the Unit 6 benchmark."""
    root = tmp_path_factory.mktemp("acceptance")
    path_a, path_b, path_truth = generator.write_dataset(root / "data", n=2500, seed=42)
    result = pipeline.run(path_a, path_b, root / "run")
    return root, result, read_truth(path_truth)


def accepted_ids(result):
    return ({r["record_id"] for r in result.ingest_a.accepted},
            {r["record_id"] for r in result.ingest_b.accepted})


def record(record_id, given, father, family, sex="M", dob="1987-03-14", locality="Kilis"):
    return normalize_record({"record_id": record_id, "given_name": given,
                             "father_name": father, "family_name": family, "sex": sex,
                             "dob": dob, "locality": locality})


def test_FR01_ingestion_sanitizes_cells_and_quarantines_bad_rows():
    """FR-01: validate the schema, strip leading formula characters, quarantine rows
    without consent_verified=true."""
    base = {"record_id": "A-1", "given_name": "Omar", "father_name": "Ali",
            "family_name": "Haddad", "sex": "M", "dob": "1990-05-02", "locality": "Kilis",
            "consent_verified": "true"}
    rows = [base,
            {**base, "record_id": "A-2", "given_name": "=HYPERLINK(\"http://x\")"},
            {**base, "record_id": "A-3", "consent_verified": "false"},
            {**base, "record_id": "A-4", "family_name": ""}]
    result = ingest_rows(rows, source="registry_a.csv")
    assert [r["record_id"] for r in result.accepted] == ["A-1", "A-2"]
    assert not result.accepted[1]["given_name"].startswith("=")
    assert result.sanitized_cells == 1
    assert {r["reason"] for r in result.quarantined} == {"no verified consent",
                                                         "missing given or family name"}


def test_FR02_normalizer_gives_one_canonical_form_per_name():
    """FR-02: standardize spelling variants, the Al-/El- article and date formats."""
    assert len({normalize_name(n) for n in ("Mohammed", "Muhammad", "Mohamed")}) == 1
    assert len({normalize_name(n) for n in ("Al-Hassan", "El Hassan", "Alhassan")}) == 1
    assert normalize_name("Ar-Rashid") == normalize_name("Al-Rashid")
    assert parse_dob("14/03/1987") == parse_dob("1987-03-14")


def test_FR03_blocking_avoids_all_pairs_and_keeps_true_pairs(run):
    """FR-03: multi-pass blocking instead of all-pairs comparison."""
    _, result, truth = run
    assert result.blocking.reduction_ratio >= 0.90
    a = [record("A-1", "Mohammed", "Ahmed", "El-Hassan")]
    b = [record("B-1", "Muhammad", "Ahmad", "Al Hassan", dob="14/03/1987"),
         record("B-2", "Fatima", "Omar", "Darwish", sex="F", dob="2001-01-05")]
    assert ("A-1", "B-1") in block(a, b).pairs


def test_FR04_matcher_scores_variants_high_and_different_people_low():
    """FR-04: weighted similarity over name and demographic fields."""
    same = compare(record("A-1", "Mohammed", "Ahmed", "El-Hassan"),
                   record("B-1", "Muhammad", "Ahmad", "Al Hassan", dob="14/03/1987"))
    other = compare(record("A-2", "Omar", "Khaled", "Darwish", dob="1975-06-01"),
                    record("B-2", "Bilal", "Samir", "Nasser", dob="1999-11-30"))
    assert same.score >= 0.92 > 0.75 > other.score
    assert {"given_name", "father_name", "family_name", "dob", "full_name"} <= set(
        same.components)


def test_FR05_three_tiers_and_tamper_evident_audit_log(run, tmp_path):
    """FR-05: auto-match / review / non-match tiers, recorded in a hash-chained log."""
    root, result, _ = run
    upper, lower = config.Settings().upper, config.Settings().lower
    assert all(p.score >= upper for p in result.routing.matches)
    assert all(lower <= p.score < upper for p in result.routing.review)
    log = root / "run" / "audit_log.jsonl"
    check = audit.verify(log)
    assert check.ok and check.entries == len(result.routing.matches) + len(result.routing.review)
    lines = log.read_text(encoding="utf-8").splitlines()
    lines[1] = lines[1].replace('"decision": "', '"decision": "x', 1)
    tampered = tmp_path / "tampered.jsonl"
    tampered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert not audit.verify(tampered).ok


def test_FR06_review_service_serves_pairs_and_saves_decisions(run, tmp_path):
    """FR-06: gray-zone pairs served over the local API; caseworker decisions saved."""
    root, _, _ = run
    folder = tmp_path / "run"
    folder.mkdir()
    for name in ("review_queue.csv", "audit_log.jsonl", "matches.csv"):
        (folder / name).write_bytes((root / "run" / name).read_bytes())
    app = create_app(folder, TOKEN)
    with TestClient(app) as client:
        pair = client.get("/api/pairs/next", headers=AUTH).json()["pair"]
        saved = client.post(f"/api/pairs/{pair['pair_id']}/decision", headers=AUTH,
                            json={"decision": "match", "seconds": 4.2})
        assert saved.status_code == 200 and saved.json()["stats"]["decided"] == 1
    app.state.store.close()
    assert (folder / "final_matches.csv").is_file()


def test_FR07_generator_writes_labelled_registries_with_hard_variants(run):
    """FR-07: synthetic registries with controlled variants (some outside the
    normalizer's rules) and ground-truth labels."""
    root, _, truth = run
    assert {"same_spelling", "spelling_variant", "typo"} <= set(truth.values())
    with (root / "data" / "registry_a.csv").open(newline="", encoding="utf-8") as handle:
        a = {r["record_id"]: r for r in csv.DictReader(handle)}
    with (root / "data" / "registry_b.csv").open(newline="", encoding="utf-8") as handle:
        b = {r["record_id"]: r for r in csv.DictReader(handle)}
    outside_rules = [p for p, v in truth.items() if v == "spelling_variant"
                     and p[0] in a and p[1] in b
                     and normalize_name(a[p[0]]["given_name"])
                     != normalize_name(b[p[1]]["given_name"])]
    assert outside_rules, "expected some variants the normalizer does not unify"


def test_FR08_evaluator_reports_error_rates_and_parity(run):
    """FR-08: precision, recall, F1, blocking recall, and per-group recall and
    false-positive-rate parity against the ground truth."""
    _, result, truth = run
    m = evaluate(truth, result.blocking.pairs, result.routing, *accepted_ids(result),
                 records_a=result.ingest_a.accepted)
    for value in (m.precision, m.recall, m.f1, m.blocking_recall,
                  m.fpr_all, m.fpr_candidates):
        assert 0.0 <= value <= 1.0
    assert set(m.recall_by_variant) == {"same_spelling", "spelling_variant", "typo"}
    assert set(m.fpr_by_group) == {"article", "no_article"}
    assert m.recall_gap is not None and m.fpr_gap is not None


@pytest.mark.slow
def test_NFR01_two_10000_record_registries_in_under_60_seconds(tmp_path):
    """NFR-01: two 10,000-record registries in under 60 seconds."""
    path_a, path_b, _ = generator.write_dataset(tmp_path / "data", n=10_000, seed=42)
    assert pipeline.run(path_a, path_b, tmp_path / "out").seconds < 60


def test_NFR02_time_of_every_decision_is_recorded_and_reported(run, tmp_path):
    """NFR-02 (automated part): every decision's time is stored, and the mean and
    median are reported, so the 15-second target can be measured."""
    root, _, _ = run
    folder = tmp_path / "run"
    folder.mkdir()
    for name in ("review_queue.csv", "audit_log.jsonl", "matches.csv"):
        (folder / name).write_bytes((root / "run" / name).read_bytes())
    app = create_app(folder, TOKEN)
    with TestClient(app) as client:
        for seconds in (4.0, 6.0, 20.0):
            pair = client.get("/api/pairs/next", headers=AUTH).json()["pair"]
            client.post(f"/api/pairs/{pair['pair_id']}/decision", headers=AUTH,
                        json={"decision": "not_match", "seconds": seconds})
        stats = client.get("/api/stats", headers=AUTH).json()
    app.state.store.close()
    assert stats["decided"] == 3
    assert stats["mean_seconds"] == pytest.approx(10.0)
    assert stats["median_seconds"] == pytest.approx(6.0)


def test_NFR03_malformed_rows_are_quarantined_without_exceptions():
    """NFR-03: malformed or unconsented rows never crash the pipeline."""
    garbage = [{}, {"record_id": None}, {"given_name": "\x00\x01"},
               {"record_id": "X", "given_name": "Ali", "family_name": "Haddad", "sex": "M",
                "dob": "31/02/1990x", "consent_verified": "true"}]
    result = ingest_rows(garbage, source="partner.csv")
    assert not result.accepted and len(result.quarantined) == len(garbage)


@pytest.mark.parametrize("n", [2500, 5000])
def test_NFR04_blocking_recall_above_98_percent(n, tmp_path):
    """NFR-04: blocking recall above 98% (here at 5,000 and 10,000 combined records;
    the Unit 6 benchmark covers up to 50,000)."""
    path_a, path_b, path_truth = generator.write_dataset(tmp_path / "data", n=n, seed=42)
    result = pipeline.run(path_a, path_b, tmp_path / "out")
    m = evaluate(read_truth(path_truth), result.blocking.pairs, result.routing,
                 *accepted_ids(result))
    assert m.blocking_recall > 0.98


def test_NFR05_api_rejects_unauthenticated_requests_and_outputs_hold_no_names(run, tmp_path):
    """NFR-05: unauthenticated API requests rejected, loopback only, no raw names in
    the final output files."""
    root, result, _ = run
    app = create_app(root / "run", TOKEN)
    with TestClient(app) as client:
        assert client.get("/api/pairs/next").status_code == 401
        assert client.get("/api/stats", headers={"X-Session-Token": "wrong"}).status_code == 401
    app.state.store.close()
    with pytest.raises(ValueError, match="loopback"):
        config.Settings(host="0.0.0.0").validated()
    names = {r[f] for r in result.ingest_a.accepted + result.ingest_b.accepted
             for f in ("given_name", "father_name", "family_name") if r[f]}
    for output in ("matches.csv", "final_matches.csv"):
        path = root / "run" / output
        if path.exists():
            cells = set(path.read_text(encoding="utf-8").replace("\n", ",").split(","))
            assert not cells & names, f"{output} contains a name"


def test_objective2_f1_false_positive_rate_and_parity(run):
    """Unit 3 Objective 2: F1 >= 0.90, false-positive rate <= 1.0%, and recall and
    false-positive-rate parity across name groups (limits in docs/SRS.md, v0.3)."""
    from translit_dedup.evaluator import FPR_GAP_LIMIT, FPR_LIMIT, RECALL_GAP_LIMIT

    _, result, truth = run
    m = evaluate(truth, result.blocking.pairs, result.routing, *accepted_ids(result),
                 records_a=result.ingest_a.accepted)
    assert m.f1 >= 0.90
    assert m.fpr_all <= FPR_LIMIT and m.fpr_candidates <= FPR_LIMIT
    assert m.recall_gap <= RECALL_GAP_LIMIT
    assert m.fpr_gap <= FPR_GAP_LIMIT
