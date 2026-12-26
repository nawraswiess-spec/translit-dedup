"""Runs the modules in order: ingestion -> normalizer -> blocker -> matcher -> adjudicator.

Outputs (all written to one folder):
  quarantine.csv     rows rejected at the gate, with the reason
  matches.csv        auto-matched pairs, record IDs and scores only (no names)
  review_queue.csv   gray-zone pairs with both records side by side, for a caseworker
  audit_log.jsonl    hash-chained, append-only log of every match and review decision
  matches_pseudonymized.csv
                     only when a pseudonym key is configured (NFR-05): the same pairs
                     with keyed pseudonyms instead of record IDs, safe to share

The review service (api.py) later reads review_queue.csv from the same folder, adds
the caseworker's decisions to the same audit log, and writes final_matches.csv
(auto-matches plus the pairs the caseworker confirmed).
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import adjudicator, blocker, ingestion, matcher
from .normalizer import normalize_record
from .softtfidf import SoftTfIdf

REVIEW_FIELDS = ["given_name", "father_name", "family_name", "sex", "dob", "locality"]


@dataclass
class PipelineResult:
    run_id: str
    ingest_a: ingestion.IngestionResult
    ingest_b: ingestion.IngestionResult
    blocking: blocker.BlockingResult
    routing: adjudicator.Routing
    seconds: float
    out_dir: Path
    full_name_method: str = "Levenshtein + SoftTFIDF"
    scored: list[matcher.ScoredPair] = field(default_factory=list, repr=False)


def run(path_a: str | Path, path_b: str | Path, out_dir: str | Path,
        apply_rules: bool = True, upper: float = adjudicator.UPPER,
        lower: float = adjudicator.LOWER, use_softtfidf: bool = True,
        pseudonym_key: str | None = None) -> PipelineResult:
    """Link two registries and write the outputs.

    apply_rules=False is the baseline without transliteration rules.
    use_softtfidf=False scores the full name with Levenshtein instead (the Unit 4 matcher).
    pseudonym_key, if given, also writes matches_pseudonymized.csv.
    """
    started = time.perf_counter()
    out = Path(out_dir)
    run_id = uuid.uuid4().hex[:8]

    ingest_a = ingestion.read_registry(path_a)
    ingest_b = ingestion.read_registry(path_b)
    out.mkdir(parents=True, exist_ok=True)   # only after both inputs were read (Unit 7)
    ingestion.write_quarantine(ingest_a.quarantined + ingest_b.quarantined,
                               out / "quarantine.csv")

    records_a = [normalize_record(r, apply_rules) for r in ingest_a.accepted]
    records_b = [normalize_record(r, apply_rules) for r in ingest_b.accepted]
    by_id_a = {r["record_id"]: r for r in records_a}
    by_id_b = {r["record_id"]: r for r in records_b}

    blocking = blocker.block(records_a, records_b)
    # IDF weights are learned from both registries, so a name common in either counts less.
    soft = (SoftTfIdf(r["n_full_name"] for r in records_a + records_b)
            if use_softtfidf else None)
    scored = matcher.score_pairs(blocking.pairs, by_id_a, by_id_b, soft, prune_below=lower)
    routing = adjudicator.route(scored, upper, lower)

    matched = [(p.id_a, p.id_b, f"{p.score:.4f}") for p in routing.matches]
    export_matches(["id_a", "id_b", "score"], matched, out / "matches.csv", pseudonym_key)
    _write_review_queue(routing.review, by_id_a, by_id_b, out / "review_queue.csv")
    adjudicator.write_audit_log(routing, out / "audit_log.jsonl", run_id)

    return PipelineResult(run_id, ingest_a, ingest_b, blocking, routing,
                          time.perf_counter() - started, out,
                          "Levenshtein + SoftTFIDF" if use_softtfidf else "Levenshtein only",
                          scored)


def pseudonym(record_id: str, key: str) -> str:
    """Keyed pseudonym (HMAC-SHA256): the same ID and key always give the same value,
    but without the key the record ID cannot be recovered or guessed from it."""
    digest = hmac.new(key.encode("utf-8"), record_id.encode("utf-8"), hashlib.sha256)
    return "P-" + digest.hexdigest()[:16]


def export_matches(header: list[str], rows: list[tuple], path: Path,
                   pseudonym_key: str | None = None) -> None:
    """Write match rows (record IDs first); with a key, also a pseudonymized copy."""
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    if pseudonym_key:
        shared = path.with_name(path.stem + "_pseudonymized.csv")
        with shared.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            writer.writerows((pseudonym(r[0], pseudonym_key), pseudonym(r[1], pseudonym_key),
                              *r[2:]) for r in rows)


def write_final_matches(run_dir: str | Path, confirmed: list[tuple[str, str, float]],
                        pseudonym_key: str | None = None) -> int:
    """Auto-matches plus caseworker-confirmed pairs -> final_matches.csv. Returns the count."""
    run_dir = Path(run_dir)
    with (run_dir / "matches.csv").open(newline="", encoding="utf-8") as handle:
        rows = [(r["id_a"], r["id_b"], r["score"], "auto") for r in csv.DictReader(handle)]
    rows += [(a, b, f"{score:.4f}", "review") for a, b, score in confirmed]
    export_matches(["id_a", "id_b", "score", "source"], rows, run_dir / "final_matches.csv",
                   pseudonym_key)
    return len(rows)


def _write_review_queue(pairs: list[matcher.ScoredPair], by_id_a: dict, by_id_b: dict,
                        path: Path) -> None:
    header = ["id_a", "id_b", "score"] + [f"a_{f}" for f in REVIEW_FIELDS] + \
             [f"b_{f}" for f in REVIEW_FIELDS]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for p in pairs:
            a, b = by_id_a[p.id_a], by_id_b[p.id_b]
            writer.writerow([p.id_a, p.id_b, f"{p.score:.4f}"]
                            + [a[f] for f in REVIEW_FIELDS] + [b[f] for f in REVIEW_FIELDS])
