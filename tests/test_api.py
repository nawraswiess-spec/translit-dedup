"""Integration tests for the review service (api.py, FR-06, NFR-02, NFR-05).

A real pipeline run on synthetic data feeds the service, so these tests cover the
whole chain: pipeline -> review_queue.csv -> SQLite store -> REST API -> audit log
-> final_matches.csv.
"""

import csv

import pytest
from fastapi.testclient import TestClient

from translit_dedup import audit, generator, pipeline
from translit_dedup.api import create_app

pytestmark = pytest.mark.integration

TOKEN = "test-session-token-0123456789"
AUTH = {"X-Session-Token": TOKEN}


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("review")
    path_a, path_b, path_truth = generator.write_dataset(root / "data", n=300, seed=5)
    pipeline.run(path_a, path_b, root / "run")
    return root


@pytest.fixture
def client(run_dir, tmp_path):
    # A fresh copy of the run folder per test, so decisions do not leak between tests.
    folder = tmp_path / "run"
    folder.mkdir()
    for name in ("review_queue.csv", "audit_log.jsonl", "matches.csv"):
        (folder / name).write_bytes((run_dir / "run" / name).read_bytes())
    app = create_app(folder, TOKEN, run_dir / "data" / "truth.csv", pseudonym_key="k" * 32)
    with TestClient(app) as c:
        c.folder = folder
        yield c
    app.state.store.close()


def test_health_needs_no_token_but_data_does(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/pairs/next").status_code == 401
    assert client.get("/api/pairs/next", headers={"X-Session-Token": "wrong"}).status_code == 401
    assert client.post("/api/pairs/1/decision", json={"decision": "match", "seconds": 2}
                       ).status_code == 401


def test_page_is_served_without_data(client):
    page = client.get("/")
    assert page.status_code == 200 and "Gray-zone review" in page.text
    assert "textContent" in page.text           # names are inserted as text, not HTML


def test_next_pair_shows_raw_and_canonical_fields(client):
    body = client.get("/api/pairs/next", headers=AUTH).json()
    pair = body["pair"]
    assert body["stats"]["decided"] == 0 and body["stats"]["total"] > 0
    assert [f["field"] for f in pair["fields"]] == ["given_name", "father_name",
                                                    "family_name", "sex", "dob", "locality"]
    given = pair["fields"][0]
    assert {"a", "b", "canonical_a", "canonical_b", "similarity"} <= set(given)
    assert 0 <= given["similarity"] <= 1


def test_decision_flows_to_store_audit_log_and_final_matches(client):
    pair = client.get("/api/pairs/next", headers=AUTH).json()["pair"]
    reply = client.post(f"/api/pairs/{pair['pair_id']}/decision", headers=AUTH,
                        json={"decision": "match", "seconds": 7.5})
    assert reply.status_code == 200
    stats = reply.json()["stats"]
    assert stats["decided"] == 1 and stats["mean_seconds"] == 7.5
    assert "reviewer_accuracy" in stats

    check = client.get("/api/audit/verify", headers=AUTH).json()
    assert check["ok"] is True
    last = client.folder.joinpath("audit_log.jsonl").read_text().splitlines()[-1]
    assert '"review_match"' in last and pair["id_a"] in last
    assert pair["fields"][0]["a"] not in last            # no names in the audit log

    with client.folder.joinpath("final_matches.csv").open() as handle:
        final = list(csv.DictReader(handle))
    assert {"source": "review", "id_a": pair["id_a"]}.items() <= final[-1].items()
    shared = client.folder.joinpath("final_matches_pseudonymized.csv").read_text()
    assert pair["id_a"] not in shared and "P-" in shared


def test_bad_requests_are_refused(client):
    pair_id = client.get("/api/pairs/next", headers=AUTH).json()["pair"]["pair_id"]
    ok = client.post(f"/api/pairs/{pair_id}/decision", headers=AUTH,
                     json={"decision": "not_match", "seconds": 3})
    assert ok.status_code == 200
    again = client.post(f"/api/pairs/{pair_id}/decision", headers=AUTH,
                        json={"decision": "match", "seconds": 3})
    assert again.status_code == 409                      # decisions are final
    assert client.post("/api/pairs/99999/decision", headers=AUTH,
                       json={"decision": "match", "seconds": 3}).status_code == 404
    assert client.post(f"/api/pairs/{pair_id + 1}/decision", headers=AUTH,
                       json={"decision": "maybe", "seconds": 3}).status_code == 422
    assert client.post(f"/api/pairs/{pair_id + 1}/decision", headers=AUTH,
                       json={"decision": "match", "seconds": -1}).status_code == 422


def test_queue_can_be_finished(client):
    total = client.get("/api/stats", headers=AUTH).json()["total"]
    for _ in range(total):
        pair = client.get("/api/pairs/next", headers=AUTH).json()["pair"]
        client.post(f"/api/pairs/{pair['pair_id']}/decision", headers=AUTH,
                    json={"decision": "not_match", "seconds": 1})
    done = client.get("/api/pairs/next", headers=AUTH).json()
    assert done["pair"] is None and done["stats"]["pending"] == 0
    assert audit.verify(client.folder / "audit_log.jsonl").ok


def test_review_stats_command(client, run_dir, capsys):
    from translit_dedup.cli import main

    pair = client.get("/api/pairs/next", headers=AUTH).json()["pair"]
    client.post(f"/api/pairs/{pair['pair_id']}/decision", headers=AUTH,
                json={"decision": "match", "seconds": 9})
    assert main(["review-stats", str(client.folder),
                 "--truth", str(run_dir / "data" / "truth.csv")]) == 0
    out = capsys.readouterr().out
    assert "mean 9.00 s" in out and "agreement with truth" in out
    assert main(["review-stats", str(run_dir)]) == 1       # no review.db there


def test_folder_without_queue_is_refused(tmp_path):
    with pytest.raises(ValueError, match="review_queue.csv"):
        create_app(tmp_path, TOKEN)
