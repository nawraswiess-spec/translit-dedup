"""Runs the modules in order: ingestion -> normalizer -> blocker -> matcher -> adjudicator.

Outputs (all written to one folder):
  quarantine.csv     rows rejected at the gate, with the reason
  matches.csv        auto-matched pairs, record IDs and scores only (no names)
  review_queue.csv   gray-zone pairs with both records side by side, for a caseworker
  audit_log.jsonl    append-only log of every match and review decision
"""

from __future__ import annotations

import csv
import time
import uuid
from dataclasses import dataclass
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


def run(path_a: str | Path, path_b: str | Path, out_dir: str | Path,
        apply_rules: bool = True, upper: float = adjudicator.UPPER,
        lower: float = adjudicator.LOWER, use_softtfidf: bool = True) -> PipelineResult:
    """Link two registries and write the outputs.

    apply_rules=False is the baseline without transliteration rules.
    use_softtfidf=False scores the full name with Levenshtein instead (the Unit 4 matcher).
    """
    started = time.perf_counter()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:8]

    ingest_a = ingestion.read_registry(path_a)
    ingest_b = ingestion.read_registry(path_b)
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

    _write_matches(routing.matches, out / "matches.csv")
    _write_review_queue(routing.review, by_id_a, by_id_b, out / "review_queue.csv")
    adjudicator.write_audit_log(routing, out / "audit_log.jsonl", run_id)

    return PipelineResult(run_id, ingest_a, ingest_b, blocking, routing,
                          time.perf_counter() - started, out,
                          "Levenshtein + SoftTFIDF" if use_softtfidf else "Levenshtein only")


def _write_matches(pairs: list[matcher.ScoredPair], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id_a", "id_b", "score"])
        writer.writerows((p.id_a, p.id_b, f"{p.score:.4f}") for p in pairs)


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
