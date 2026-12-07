"""Module 5: three-zone threshold router and audit log (FR-05).

Scored pairs are routed into three zones:

  * score >= UPPER            -> auto-match
  * LOWER <= score < UPPER    -> human review (sent to the caseworker queue)
  * score < LOWER             -> non-match (both records are kept as separate people)

Thresholds are preliminary and will be calibrated on synthetic data in Unit 6.
Each person can be matched at most once (one-to-one), taking the highest scores first.

Every decision is appended to an audit log that holds record IDs and scores
only, never names. Hash chaining of the log is planned for Unit 6.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .matcher import ScoredPair

UPPER = 0.92
LOWER = 0.75


@dataclass
class Routing:
    matches: list[ScoredPair] = field(default_factory=list)
    review: list[ScoredPair] = field(default_factory=list)
    non_matches: list[ScoredPair] = field(default_factory=list)


def route(scored: list[ScoredPair], upper: float = UPPER, lower: float = LOWER) -> Routing:
    """Route pairs into the three zones, enforcing one-to-one matching.

    Pairs are processed from highest to lowest score. Once a record has been
    auto-matched, any lower-scoring pair that uses it again is treated as a non-match.
    """
    if not 0 <= lower <= upper <= 1:
        raise ValueError("thresholds must satisfy 0 <= lower <= upper <= 1")
    routing = Routing()
    used_a: set[str] = set()
    used_b: set[str] = set()
    for pair in sorted(scored, key=lambda p: -p.score):
        if pair.id_a in used_a or pair.id_b in used_b:
            routing.non_matches.append(pair)
        elif pair.score >= upper:
            routing.matches.append(pair)
            used_a.add(pair.id_a)
            used_b.add(pair.id_b)
        elif pair.score >= lower:
            routing.review.append(pair)
        else:
            routing.non_matches.append(pair)
    return routing


def write_audit_log(routing: Routing, path: str | Path, run_id: str) -> int:
    """Append one JSON line per decision (append-only). Returns the number of lines."""
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines = 0
    with Path(path).open("a", encoding="utf-8") as log:
        for decision, pairs in (("auto_match", routing.matches),
                                ("review", routing.review)):
            for p in pairs:
                entry = {"run": run_id, "time": timestamp, "decision": decision,
                         "id_a": p.id_a, "id_b": p.id_b, "score": p.score}
                log.write(json.dumps(entry) + "\n")
                lines += 1
    return lines
