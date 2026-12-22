"""Review store: the caseworker queue in a local SQLite database (FR-06, NFR-02).

The pipeline writes the gray-zone pairs to review_queue.csv. The first time the
review service opens a run folder, load_queue() copies them into review.db in the
same folder; loading again adds nothing twice, so the service can be stopped and
restarted without losing or repeating work. Each decision is saved with the time
the caseworker spent on the pair, which is the NFR-02 usability measurement.

SQLite is part of Python's standard library, so the store needs no database server
and no extra package on an offline laptop.
"""

from __future__ import annotations

import csv
import json
import sqlite3
import statistics
import threading
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ["given_name", "father_name", "family_name", "sex", "dob", "locality"]
DECISIONS = ("match", "not_match")

SCHEMA = """
CREATE TABLE IF NOT EXISTS pairs (
    pair_id    INTEGER PRIMARY KEY,
    id_a       TEXT NOT NULL,
    id_b       TEXT NOT NULL,
    score      REAL NOT NULL,
    record_a   TEXT NOT NULL,   -- JSON with the raw fields of record A
    record_b   TEXT NOT NULL,   -- JSON with the raw fields of record B
    decision   TEXT CHECK (decision IN ('match', 'not_match')),
    seconds    REAL,            -- time the caseworker took for this pair
    decided_at TEXT,
    UNIQUE (id_a, id_b)
);
"""


class AlreadyDecided(Exception):
    """The pair has a decision already; decisions are final (see the audit log)."""


class ReviewStore:
    def __init__(self, db_path: str | Path) -> None:
        self.path = Path(db_path)
        # One connection shared by the service's worker threads, guarded by a lock.
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._conn:
            self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def load_queue(self, csv_path: str | Path) -> int:
        """Copy review_queue.csv into the database. Returns the number of new pairs."""
        with Path(csv_path).open(newline="", encoding="utf-8") as handle:
            rows = [(r["id_a"], r["id_b"], float(r["score"]),
                     json.dumps({f: r[f"a_{f}"] for f in FIELDS}, ensure_ascii=False),
                     json.dumps({f: r[f"b_{f}"] for f in FIELDS}, ensure_ascii=False))
                    for r in csv.DictReader(handle)]
        with self._lock, self._conn:
            before = self._count("1=1")
            self._conn.executemany(
                "INSERT OR IGNORE INTO pairs (id_a, id_b, score, record_a, record_b) "
                "VALUES (?, ?, ?, ?, ?)", rows)
            return self._count("1=1") - before

    def _count(self, where: str) -> int:
        return self._conn.execute(f"SELECT COUNT(*) FROM pairs WHERE {where}").fetchone()[0]

    @staticmethod
    def _as_dict(row: sqlite3.Row) -> dict:
        pair = dict(row)
        pair["record_a"] = json.loads(pair["record_a"])
        pair["record_b"] = json.loads(pair["record_b"])
        return pair

    def get(self, pair_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM pairs WHERE pair_id = ?",
                                     (pair_id,)).fetchone()
        return self._as_dict(row) if row else None

    def next_pending(self) -> dict | None:
        """The next pair without a decision, in queue order (highest score first)."""
        with self._lock:
            row = self._conn.execute("SELECT * FROM pairs WHERE decision IS NULL "
                                     "ORDER BY pair_id LIMIT 1").fetchone()
        return self._as_dict(row) if row else None

    def decide(self, pair_id: int, decision: str, seconds: float) -> dict:
        """Save a decision. Raises KeyError for an unknown pair, AlreadyDecided if final."""
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {DECISIONS}")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE pairs SET decision = ?, seconds = ?, decided_at = ? "
                "WHERE pair_id = ? AND decision IS NULL",
                (decision, round(seconds, 2), now, pair_id))
            if cursor.rowcount == 0:
                exists = self._conn.execute("SELECT 1 FROM pairs WHERE pair_id = ?",
                                            (pair_id,)).fetchone()
                if exists:
                    raise AlreadyDecided(pair_id)
                raise KeyError(pair_id)
        return self.get(pair_id)

    def confirmed(self) -> list[tuple[str, str, float]]:
        """Pairs the caseworker confirmed as the same person: (id_a, id_b, score)."""
        with self._lock:
            rows = self._conn.execute("SELECT id_a, id_b, score FROM pairs "
                                      "WHERE decision = 'match' ORDER BY pair_id").fetchall()
        return [(r["id_a"], r["id_b"], r["score"]) for r in rows]

    def stats(self, truth: dict[tuple[str, str], str] | None = None) -> dict:
        """Progress and NFR-02 timing; with a truth file, also reviewer accuracy."""
        with self._lock:
            rows = self._conn.execute("SELECT id_a, id_b, decision, seconds FROM pairs "
                                      "WHERE decision IS NOT NULL").fetchall()
            total = self._count("1=1")
        times = [r["seconds"] for r in rows]
        result = {
            "total": total,
            "decided": len(rows),
            "pending": total - len(rows),
            "confirmed_matches": sum(r["decision"] == "match" for r in rows),
            "mean_seconds": round(statistics.mean(times), 2) if times else None,
            "median_seconds": round(statistics.median(times), 2) if times else None,
        }
        if truth is not None:
            correct = sum((r["decision"] == "match") == ((r["id_a"], r["id_b"]) in truth)
                          for r in rows)
            result["reviewer_accuracy"] = round(correct / len(rows), 4) if rows else None
            result["false_merges"] = sum(r["decision"] == "match"
                                         and (r["id_a"], r["id_b"]) not in truth for r in rows)
            result["missed_duplicates"] = sum(r["decision"] == "not_match"
                                              and (r["id_a"], r["id_b"]) in truth for r in rows)
        return result
