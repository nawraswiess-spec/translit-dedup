"""Module 1: ingestion, schema validation and consent gate (FR-01, NFR-03).

Every row from a partner CSV is checked before it can reach the rest of the
pipeline. Rows that fail are not dropped silently: they go to a quarantine list
with the reason, so a data officer can follow up with the partner.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .normalizer import parse_dob

REQUIRED_COLUMNS = [
    "record_id",
    "given_name",
    "father_name",
    "family_name",
    "sex",
    "dob",
    "locality",
    "consent_verified",
]

# Characters that make spreadsheet programs treat a cell as a formula
# (OWASP CSV injection guidance): = + - @ tab and carriage return.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass
class IngestionResult:
    accepted: list[dict[str, str]] = field(default_factory=list)
    quarantined: list[dict[str, str]] = field(default_factory=list)
    sanitized_cells: int = 0


def sanitize_cell(value: str) -> tuple[str, bool]:
    """Strip leading formula characters. Returns (clean value, whether it changed)."""
    cleaned = value.strip()
    changed = False
    while cleaned.startswith(FORMULA_PREFIXES):
        cleaned = cleaned[1:].lstrip()
        changed = True
    return cleaned, changed


def validate_row(row: dict[str, str], seen_ids: set[str]) -> str | None:
    """Return None if the row is valid, otherwise the quarantine reason."""
    if row["consent_verified"].strip().lower() != "true":
        return "no verified consent"
    if not row["record_id"]:
        return "missing record_id"
    if row["record_id"] in seen_ids:
        return "duplicate record_id"
    if not row["given_name"] or not row["family_name"]:
        return "missing given or family name"
    if row["sex"].upper()[:1] not in {"M", "F"}:
        return "sex must be M or F"
    if row["dob"] and parse_dob(row["dob"]).year is None:
        return "unreadable date of birth"
    return None


def ingest_rows(rows: list[dict[str, str]], source: str = "") -> IngestionResult:
    """Validate and sanitize rows that have already been read from a CSV file."""
    result = IngestionResult()
    seen_ids: set[str] = set()
    for line_no, raw in enumerate(rows, start=2):  # line 1 is the header
        row: dict[str, str] = {}
        for column in REQUIRED_COLUMNS:
            value, changed = sanitize_cell(raw.get(column) or "")
            row[column] = value
            result.sanitized_cells += changed
        reason = validate_row(row, seen_ids)
        if reason:
            result.quarantined.append({**row, "source": source, "line": str(line_no),
                                       "reason": reason})
        else:
            seen_ids.add(row["record_id"])
            row["source"] = source
            result.accepted.append(row)
    return result


def read_registry(path: str | Path) -> IngestionResult:
    """Read a partner CSV file and run it through the gate.

    Raises ValueError if required columns are missing, so a wrongly formatted
    export is rejected as a whole instead of producing misleading matches.
    """
    path = Path(path)
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path.name}: missing required columns: {', '.join(missing)}")
        rows = list(reader)
    return ingest_rows(rows, source=path.stem)


def write_quarantine(rows: list[dict[str, str]], path: str | Path) -> None:
    """Write quarantined rows (with their reasons) for follow-up."""
    columns = REQUIRED_COLUMNS + ["source", "line", "reason"]
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
