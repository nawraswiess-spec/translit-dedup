"""Hash-chained, append-only audit log (FR-05, NFR-05).

Each line of the log is one JSON decision. Every entry stores the hash of the entry
before it (``prev``) and its own hash: SHA-256 over its content, ``prev`` included.
Editing, deleting or reordering any earlier line therefore breaks every hash after
it, and verify() finds the first line where the chain no longer holds.

The log holds record IDs, scores and decisions only, never names. Both the pipeline
(auto-matches and pairs sent to review) and the review service (caseworker
decisions) write to it through append().
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

GENESIS = "0" * 64          # the "previous hash" of the very first entry
_lock = threading.Lock()    # the review service may handle requests in parallel


def _digest(entry: dict) -> str:
    body = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def last_hash(path: str | Path) -> str:
    """Hash of the newest entry, or GENESIS for a new or empty log."""
    path = Path(path)
    if not path.is_file():
        return GENESIS
    last = ""
    with path.open(encoding="utf-8") as log:
        for line in log:
            if line.strip():
                last = line
    if not last:
        return GENESIS
    entry = json.loads(last)
    if "hash" not in entry:
        raise ValueError(f"{path.name} was written by an older version without hash "
                         "chaining; use a new output folder")
    return entry["hash"]


def append(path: str | Path, entries: Iterable[dict]) -> int:
    """Chain and append entries to the log. Returns how many were written."""
    with _lock:
        prev = last_hash(path)
        written = 0
        with Path(path).open("a", encoding="utf-8") as log:
            for entry in entries:
                chained = {k: v for k, v in entry.items() if k not in ("prev", "hash")}
                chained["prev"] = prev
                chained["hash"] = prev = _digest(chained)
                log.write(json.dumps(chained, ensure_ascii=False) + "\n")
                written += 1
        return written


@dataclass
class Verification:
    ok: bool
    entries: int
    first_bad_line: int | None = None
    reason: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def verify(path: str | Path) -> Verification:
    """Recompute the whole chain. ok is False at the first line that does not fit."""
    prev = GENESIS
    count = 0
    with Path(path).open(encoding="utf-8") as log:
        for line_no, line in enumerate(log, start=1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                return Verification(False, count, line_no, "line is not valid JSON")
            stored = entry.pop("hash", None)
            if entry.get("prev") != prev:
                return Verification(False, count, line_no,
                                    "link to the previous entry is broken")
            if stored != _digest(entry):
                return Verification(False, count, line_no,
                                    "entry content does not match its hash")
            prev = stored
            count += 1
    return Verification(True, count)
