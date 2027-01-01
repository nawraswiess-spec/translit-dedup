# Transliteration-Aware Beneficiary Deduplication for Humanitarian Registration

[![CI](https://github.com/nawraswiess-spec/translit-dedup/actions/workflows/ci.yml/badge.svg?branch=development)](https://github.com/nawraswiess-spec/translit-dedup/actions/workflows/ci.yml)

MSIT 5910 Capstone Project (University of the People, AY2027-T2): offline probabilistic record linkage for Arabic-to-Latin humanitarian beneficiary registries.

**Project portfolio:** https://nawraswiess-spec.github.io/translit-dedup/

The system links two partner NGO registries (CSV) on a local field laptop without cloud services. It checks schema and consent at ingestion, normalizes Arabic-to-Latin name variants, reduces comparisons with blocking, scores candidate pairs with Jaro-Winkler, Levenshtein, and SoftTFIDF, and routes uncertain pairs to a caseworker for review.

## Repository Structure

| Folder | Contents |
|---|---|
| `src/translit_dedup/` | Pipeline and evaluation modules (Python package) |
| `tests/` | `pytest` tests at four levels: unit, integration, system and acceptance |
| `docs/` | Requirements (`SRS.md`), ethics specifications, deployment and configuration guide (`DEPLOYMENT.md`), and the portfolio page (`index.html`, published with GitHub Pages) |
| `design/` | Architecture diagram (SVG and PNG) |
| `constraints.txt` | Exact package versions the tests passed with, used to build the offline bundle |

## Quick Start

Requires Python 3.11 or later. From the repository folder:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"      # Windows
.venv\Scripts\python -m translit_dedup demo --compare
.venv\Scripts\python -m pytest
.venv\Scripts\python -m pytest -m slow      # NFR-01 performance test (10,000 records)
.venv\Scripts\python -m pytest -m acceptance -v   # one test per SRS requirement
```

On Linux or macOS use `.venv/bin/python` instead of `.venv\Scripts\python`.

`demo` generates two synthetic partner registries (`out/data/`), links them, and prints the evaluation; `--compare` also runs a baseline without the transliteration rules. To link your own files: `python -m translit_dedup run registry_a.csv registry_b.csv --out out`.

Outputs: `quarantine.csv` (rows rejected at the gate, with reasons), `matches.csv` (record IDs and scores only), `review_queue.csv` (gray-zone pairs for a caseworker), and `audit_log.jsonl` (hash-chained, append-only decision log). With `TRANSLIT_DEDUP_PSEUDONYM_KEY` set, `matches_pseudonymized.csv` is written as well.

Review the gray-zone pairs and evaluate the system (Unit 6):

```
.venv\Scripts\python -m translit_dedup review out\normalized          # local review screen (FR-06)
.venv\Scripts\python -m translit_dedup review-stats out\normalized --truth out\data\truth.csv
.venv\Scripts\python -m translit_dedup verify-log out\normalized\audit_log.jsonl
.venv\Scripts\python -m translit_dedup bench                           # 5,000 to 50,000 records
.venv\Scripts\python -m translit_dedup calibrate                       # threshold grid, seed 7
```

The review screen runs on `127.0.0.1` only and needs the session token printed when it starts. Settings (thresholds, port) come from `translit-dedup.toml`, `TRANSLIT_DEDUP_*` environment variables or flags; see `docs/DEPLOYMENT.md` for the full list and the offline installation steps.

## Modules

| Module | Requirement | Status (Unit 6) |
|---|---|---|
| `ingestion.py` | FR-01 | Schema checks, consent gate, quarantine, formula-injection sanitizing |
| `normalizer.py` | FR-02 | Arabic-to-Latin spelling rules, date parsing |
| `blocker.py` | FR-03 | Three-pass blocking with a birth-year window |
| `matcher.py` | FR-04 | Jaro-Winkler per name field; full name scored with Levenshtein raised by SoftTFIDF; date/sex/locality agreement; bound-based pruning; pairs below the review threshold are not kept in memory (Unit 6) |
| `softtfidf.py` | FR-04 | SoftTFIDF token similarity with IDF weights learned from both registries (Unit 5) |
| `adjudicator.py` | FR-05 | Three-zone routing, one-to-one matching, audit entries |
| `audit.py` | FR-05, NFR-05 | SHA-256 hash-chained audit log and its verification (Unit 6) |
| `api.py` | FR-06, NFR-02, NFR-05 | Local FastAPI review service and page: session token, loopback only, timing per decision (Unit 6) |
| `store.py` | FR-06, NFR-02 | SQLite review queue with decisions and time per decision (Unit 6) |
| `config.py` | NFR-05 | Settings file, environment variables and flags, validated at start-up (Unit 6) |
| `bench.py` | FR-08, NFR-01, NFR-04 | Benchmark (accuracy, runtime, throughput, peak memory) and threshold calibration (Unit 6) |
| `generator.py` | FR-07 | Synthetic registries with spelling variants, typos, and invalid rows |
| `evaluator.py` | FR-08 | Precision, recall, F1, blocking recall, recall by variant type |

## Branching Model

- `main`: tested milestone releases only
- `development`: integration branch
- `feature/*`: one change per branch, merged into `development` through a pull request

`main` is protected: changes arrive only through a pull request whose CI checks have passed. Each milestone on `main` gets an annotated tag and a GitHub Release:

| Tag | Milestone |
|---|---|
| `v0.0.1` | Unit 3: requirements and design baseline (SRS, architecture) |
| `v0.1.0` | Unit 4: initial working prototype with CI |
| `v0.2.0` | Unit 5: SoftTFIDF core algorithm and expanded unit tests |
| `v0.3.0` | Unit 6: integrated review service, evaluation harness and deployment guide |
| `v0.4.0` | Unit 7: system and acceptance testing, false-positive rate and parity, maintenance plan |
| `v0.5.0` | Unit 8: final release with dependency updates, documentation fixes and the portfolio page |

Commits use conventional prefixes (`chore:`, `docs:`, `design:`, `feat:`, `test:`). Requirement IDs from `docs/SRS.md` (FR-01 to FR-08, NFR-01 to NFR-05) appear in commit messages and pull request titles for traceability.

## Continuous Integration

GitHub Actions (`.github/workflows/ci.yml`) runs on every pull request into `development` or `main` and on every push to them. It can also be started by hand from the Actions tab (`workflow_dispatch`). It installs the package on Python 3.12 and 3.14 on Linux with the newest dependency versions, checks code style with `ruff`, and runs the `pytest` suite with a coverage gate of 85%. A second job runs every test level on Windows with the exact versions in `constraints.txt`, the configuration shipped to field laptops. A pull request is merged into `main` only when the required checks pass. Dependabot (`.github/dependabot.yml`) checks dependencies weekly and opens its pull requests against `development`.

## Testing

Tests are grouped into four levels with pytest markers:

| Level | Command | What it covers |
|---|---|---|
| Unit | `pytest -m unit` | One module at a time: white-box steps (tokenizing, IDF weights, blocking keys, threshold boundaries) and black-box scores |
| Integration | `pytest -m integration` | Modules working together in one process: pipeline runs on synthetic data, the review API with its SQLite store and audit log, the benchmark |
| System | `pytest -m system` | The command-line tool and the review service started as separate processes and checked from outside: exit codes, messages, files and HTTP responses |
| Acceptance | `pytest -m acceptance -v` | One test per requirement in `docs/SRS.md` (FR-01 to FR-08, NFR-01 to NFR-05) and one for Unit 3 Objective 2 |

`pytest` alone runs every level except the slow 10,000-record NFR-01 test, which `pytest -m slow` and `pytest -m acceptance` include. The test summary for each release, with known limitations, is kept in the release notes; maintenance procedures are in `MAINTENANCE.md` and the release history in `CHANGELOG.md`.

## Status

Unit 8 (v0.5.0): final capstone release. Six Dependabot updates were merged after CI passed on Linux and Windows. rapidfuzz 4.0.1 is a major version, so `bench` was run before and after the update: the matches and the review queue were byte-identical at every size, so the published results still hold. The SRS, the Unit 3 ethics baseline and the architecture diagram now describe the security controls as built, recall by variant type is printed with the same precision as the recall gap, and the project portfolio is published from `docs/`.

Unit 7 (v0.4.0): the system is tested at four levels, with one acceptance test per requirement. The evaluator now reports the false-positive rate (over all non-matching pairs and after blocking) and two parity checks: recall across variant types and false-positive rate across family names with and without the Arabic article (FR-08, Unit 3 Objective 2). A Windows CI job tests the pinned versions shipped to field laptops, and `MAINTENANCE.md` describes how fixes, updates and enhancement requests are handled. The review screen now warns when the two fathers' names differ, the cause of most wrong "same person" decisions in the Unit 6 review session.

Unit 6 (v0.3.0): the modules are integrated into one system. The pipeline hands its gray-zone pairs to a local review service (FastAPI, SQLite) that records each caseworker decision and its timing, writes it to a SHA-256 hash-chained audit log, and produces `final_matches.csv`. Settings are managed through a validated settings file and environment variables, outputs can be pseudonymized with a keyed hash, and `bench` and `calibrate` measure accuracy, runtime, throughput and memory. The first benchmark showed peak memory growing with the number of candidate pairs, so the matcher now keeps only pairs that can still reach the review band; the matches and the review queue are unchanged (regression test in `test_matcher.py`). Encryption at rest uses full-disk encryption (BitLocker) because the target laptop's application control policy blocks the `cryptography` library (see the SRS change log).

## Data

No real beneficiary data is stored in this repository. Evaluation uses synthetic registries, and `data/*.csv` is excluded by `.gitignore`.

## Development Note

Parts of the initial code were drafted with an AI coding assistant and then reviewed, run, and tested by the author.

## License

MIT (see `LICENSE`).
