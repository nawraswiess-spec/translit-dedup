# Transliteration-Aware Beneficiary Deduplication for Humanitarian Registration

[![CI](https://github.com/nawraswiess-spec/translit-dedup/actions/workflows/ci.yml/badge.svg?branch=development)](https://github.com/nawraswiess-spec/translit-dedup/actions/workflows/ci.yml)

MSIT 5910 Capstone Project (University of the People, AY2027-T2): offline probabilistic record linkage for Arabic-to-Latin humanitarian beneficiary registries.

The system links two partner NGO registries (CSV) on a local field laptop without cloud services. It checks schema and consent at ingestion, normalizes Arabic-to-Latin name variants, reduces comparisons with blocking, scores candidate pairs with Jaro-Winkler, Levenshtein, and SoftTFIDF, and routes uncertain pairs to a caseworker for review.

## Repository Structure

| Folder | Contents |
|---|---|
| `src/translit_dedup/` | Pipeline and evaluation modules (Python package) |
| `tests/` | `pytest` unit and end-to-end tests |
| `docs/` | Requirements (`SRS.md`) and ethics specifications |
| `design/` | Architecture diagram (SVG and PNG) |

## Quick Start

Requires Python 3.11 or later. From the repository folder:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"      # Windows
.venv\Scripts\python -m translit_dedup demo --compare
.venv\Scripts\python -m pytest
.venv\Scripts\python -m pytest -m slow      # NFR-01 performance test (10,000 records)
```

On Linux or macOS use `.venv/bin/python` instead of `.venv\Scripts\python`.

`demo` generates two synthetic partner registries (`out/data/`), links them, and prints the evaluation; `--compare` also runs a baseline without the transliteration rules. To link your own files: `python -m translit_dedup run registry_a.csv registry_b.csv --out out`.

Outputs: `quarantine.csv` (rows rejected at the gate, with reasons), `matches.csv` (record IDs and scores only), `review_queue.csv` (gray-zone pairs for a caseworker), and `audit_log.jsonl` (append-only decision log).

## Modules

| Module | Requirement | Status (Unit 5) |
|---|---|---|
| `ingestion.py` | FR-01 | Schema checks, consent gate, quarantine, formula-injection sanitizing |
| `normalizer.py` | FR-02 | Arabic-to-Latin spelling rules, date parsing |
| `blocker.py` | FR-03 | Three-pass blocking with a birth-year window |
| `matcher.py` | FR-04 | Jaro-Winkler per name field; full name scored with Levenshtein raised by SoftTFIDF; date/sex/locality agreement; bound-based pruning |
| `softtfidf.py` | FR-04 | SoftTFIDF token similarity with IDF weights learned from both registries (Unit 5) |
| `adjudicator.py` | FR-05 | Three-zone routing, one-to-one matching, audit log; hash chaining in Unit 6 |
| `api.py` | FR-06 | Local FastAPI review interface: moved to Unit 6, together with its security controls |
| `generator.py` | FR-07 | Synthetic registries with spelling variants, typos, and invalid rows |
| `evaluator.py` | FR-08 | Precision, recall, F1, blocking recall, recall by variant type |

## Branching Model

- `main`: reviewed milestone releases only
- `development`: integration branch
- `feature/*`: one change per branch, merged into `development` through a pull request

`main` is protected: changes arrive only through a pull request whose CI checks have passed. Each milestone on `main` gets an annotated tag and a GitHub Release:

| Tag | Milestone |
|---|---|
| `v0.0.1` | Unit 3: requirements and design baseline (SRS, architecture) |
| `v0.1.0` | Unit 4: initial working prototype with CI |
| `v0.2.0` | Unit 5: SoftTFIDF core algorithm and expanded unit tests |

Commits use conventional prefixes (`chore:`, `docs:`, `design:`, `feat:`, `test:`). Requirement IDs from `docs/SRS.md` (FR-01 to FR-08, NFR-01 to NFR-05) appear in commit messages and pull request titles for traceability.

## Continuous Integration

GitHub Actions (`.github/workflows/ci.yml`) runs on every pull request into `development` or `main` and on every push to them. It can also be started by hand from the Actions tab (`workflow_dispatch`). It installs the package on Python 3.12 and 3.14, checks code style with `ruff`, and runs the `pytest` suite with a coverage gate of 85%. A pull request is merged only when these checks pass. Dependabot (`.github/dependabot.yml`) checks dependencies weekly and opens its pull requests against `development`.

## Testing

The suite mixes white-box unit tests (internal steps such as tokenizing, IDF weights, threshold boundaries and blocking keys) with black-box tests (scores and outputs for given inputs, and end-to-end runs on synthetic data that check the SRS targets). The 10,000-record NFR-01 performance test is marked `slow` and skipped by default so CI stays fast; run it with `pytest -m slow`.

## Status

Unit 5 (v0.2.0): SoftTFIDF full-name scoring, bound-based pruning, and an expanded unit test suite. Unit 6 adds the local review interface (`api.py`) with its security controls (session tokens, Fernet encryption at rest, hash-chained audit log) and threshold calibration.

## Data

No real beneficiary data is stored in this repository. Evaluation uses synthetic registries, and `data/*.csv` is excluded by `.gitignore`.

## Development Note

Parts of the initial code were drafted with an AI coding assistant and then reviewed, run, and tested by the author.

## License

MIT (see `LICENSE`).
