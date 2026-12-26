"""Module 6: local review service (FR-06, NFR-02, NFR-05).

A FastAPI application that shows the gray-zone pairs to a caseworker one at a time,
raw and canonical fields side by side, and records each decision.

Flow between the modules:
  pipeline.run  --review_queue.csv-->  store.ReviewStore.load_queue (review.db)
  browser page (static/review.html)  --HTTP/JSON-->  this API
  this API  --SQL-->  store.ReviewStore (review.db)
  this API  --append-->  audit.append (hash-chained audit_log.jsonl)
  this API  --write-->  pipeline.write_final_matches (final_matches.csv)

Security controls (NFR-05):
  * the service listens on the loopback interface only (checked in config.py);
  * every /api/ route except /api/health needs the session token in the
    X-Session-Token header. The token is printed once when the service starts and
    reaches the page in the URL fragment (#token=...), which browsers never send to
    a server, so it does not appear in request logs;
  * decisions go to the audit log with record IDs only, never names.
"""

from __future__ import annotations

import secrets
import webbrowser
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import __version__, audit, pipeline
from .config import Settings
from .evaluator import read_truth
from .matcher import compare
from .normalizer import BirthDate, normalize_record
from .store import FIELDS, AlreadyDecided, ReviewStore

LABELS = {"given_name": "Given name", "father_name": "Father's name",
          "family_name": "Family name", "sex": "Sex", "dob": "Date of birth",
          "locality": "Locality"}
CANONICAL = {"given_name": "n_given_name", "father_name": "n_father_name",
             "family_name": "n_family_name", "sex": "n_sex", "dob": "n_dob",
             "locality": "n_locality"}


class DecisionIn(BaseModel):
    """Body of POST /api/pairs/{pair_id}/decision."""

    decision: Literal["match", "not_match"]
    seconds: float = Field(ge=0, le=3600, description="time spent on the pair, in seconds")


def _show(value: object) -> str:
    if isinstance(value, BirthDate):
        if value.year is None:
            return "unknown"
        if value.month is None:
            return f"{value.year} (year only)"
        return f"{value.year}-{value.month:02d}-{value.day:02d}"
    return str(value)


# Unit 7 (perfective maintenance): in the Unit 6 review session, five of the six wrong
# "same person" decisions were on pairs whose fathers' names differed. Below this
# Jaro-Winkler similarity of the canonical fathers' names the page shows a warning.
# 0.85 flags over 99% of pairs of different names from the generator's name lists,
# and about 2% of single-letter typos (a false alarm only asks for a second look).
FATHER_WARNING_BELOW = 0.85
FATHER_WARNING = ("The fathers' names are different. In Arabic naming, a different "
                  "father's name usually means a different person, such as a cousin or "
                  "a namesake. Choose \"Same person\" only if the difference is a spelling "
                  "variant or a typing error.")


def explain(pair: dict) -> dict:
    """Turn a stored pair into the side-by-side view the page shows."""
    a = normalize_record({"record_id": pair["id_a"], **pair["record_a"]})
    b = normalize_record({"record_id": pair["id_b"], **pair["record_b"]})
    components = compare(a, b).components   # per-field similarity, 0 to 1
    rows = [{"field": f, "label": LABELS[f],
             "a": pair["record_a"][f], "b": pair["record_b"][f],
             "canonical_a": _show(a[CANONICAL[f]]), "canonical_b": _show(b[CANONICAL[f]]),
             "similarity": round(components[f], 2)} for f in FIELDS]
    warnings = []
    if (a["n_father_name"] and b["n_father_name"]
            and components["father_name"] < FATHER_WARNING_BELOW):
        warnings.append({"field": "father_name", "text": FATHER_WARNING})
    return {"pair_id": pair["pair_id"], "id_a": pair["id_a"], "id_b": pair["id_b"],
            "score": pair["score"], "fields": rows, "warnings": warnings}


def create_app(run_dir: str | Path, token: str, truth_path: str | Path | None = None,
               pseudonym_key: str | None = None) -> FastAPI:
    """Build the service for one run folder (the --out folder of a pipeline run)."""
    run_dir = Path(run_dir)
    queue_csv = run_dir / "review_queue.csv"
    if not queue_csv.is_file():
        raise ValueError(f"no review_queue.csv in {run_dir}: run the pipeline first")
    store = ReviewStore(run_dir / "review.db")
    store.load_queue(queue_csv)
    audit_path = run_dir / "audit_log.jsonl"
    truth = read_truth(truth_path) if truth_path else None
    page = resources.files("translit_dedup").joinpath("static/review.html").read_text("utf-8")

    def require_token(
        x_session_token: Annotated[str | None, Header()] = None,
    ) -> None:
        if x_session_token is None or not secrets.compare_digest(x_session_token, token):
            raise HTTPException(status_code=401, detail="missing or invalid session token")

    app = FastAPI(title="translit-dedup review service", version=__version__,
                  description="Local caseworker review of gray-zone pairs (FR-06).")
    app.state.store = store
    secured = [Depends(require_token)]

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def review_page() -> str:
        return page

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/pairs/next", dependencies=secured)
    def next_pair() -> dict:
        pair = store.next_pending()
        return {"pair": explain(pair) if pair else None, "stats": store.stats(truth)}

    @app.post("/api/pairs/{pair_id}/decision", dependencies=secured)
    def decide(pair_id: int, body: DecisionIn) -> dict:
        try:
            pair = store.decide(pair_id, body.decision, body.seconds)
        except KeyError:
            raise HTTPException(status_code=404, detail="no such pair") from None
        except AlreadyDecided:
            raise HTTPException(status_code=409, detail="this pair was already decided") from None
        audit.append(audit_path, [{
            "run": "review", "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "decision": f"review_{body.decision}", "id_a": pair["id_a"],
            "id_b": pair["id_b"], "score": pair["score"]}])
        pipeline.write_final_matches(run_dir, store.confirmed(), pseudonym_key)
        return {"saved": True, "stats": store.stats(truth)}

    @app.get("/api/stats", dependencies=secured)
    def stats() -> dict:
        return store.stats(truth)

    @app.get("/api/audit/verify", dependencies=secured)
    def verify_audit() -> dict:
        return audit.verify(audit_path).as_dict()

    return app


def serve(run_dir: str | Path, settings: Settings,
          open_browser: bool = True) -> None:  # pragma: no cover - starts a real server
    """Start the review service and print the one-time link with the session token."""
    import uvicorn

    token = settings.token or secrets.token_urlsafe(24)
    app = create_app(run_dir, token, pseudonym_key=settings.pseudonym_key)
    host = f"[{settings.host}]" if ":" in settings.host else settings.host
    url = f"http://{host}:{settings.port}/#token={token}"
    stats = app.state.store.stats()
    print(f"Review queue: {stats['total']} pairs ({stats['pending']} pending) in {run_dir}")
    print(f"Open this link in the browser on this laptop (it holds the session token):\n  {url}")
    print("Stop the service with Ctrl+C.")
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")
