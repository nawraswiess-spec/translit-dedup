# Changelog

All notable changes to translit-dedup are listed here, newest first.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/): a patch release (0.4.x) fixes bugs, a minor release (0.x.0) adds features without breaking existing input or output files, and a major release would change the CSV formats or outputs. Requirement IDs refer to `docs/SRS.md`.

## [0.4.0] - 2026-12-26 (Unit 7: system testing and maintenance)

### Added
- Four test levels, selected with pytest markers: `unit`, `integration`, `system` and `acceptance` (`pytest -m system`, and so on).
- System tests (`tests/test_system.py`) that run the command-line tool and the review service as separate processes and check exit codes, on-screen messages, output files and HTTP responses.
- Acceptance tests (`tests/test_acceptance.py`): one test per SRS requirement (FR-01 to FR-08, NFR-01 to NFR-05) and one for Unit 3 Objective 2.
- False-positive rate over all non-matching pairs and after blocking, recall parity across variant types, and FPR parity across family-name groups (FR-08, Objective 2). `demo`, `run --truth` and `bench` print them with a pass/fail line for Objective 2.
- A Windows CI job that installs the exact versions in `constraints.txt` on Python 3.14, the shipped configuration of the field laptops.
- `CHANGELOG.md`, `MAINTENANCE.md`, issue templates for bug reports and enhancement requests, and a pull request checklist.
- A warning on the review screen when the two fathers' names differ (Jaro-Winkler below 0.85). In the Unit 6 session, five of the six wrong "same person" decisions were on such pairs; on that session's 89-pair queue the warning appears on 44 pairs, 43 of which are different people.

### Changed
- Clearer error messages: a missing file or folder is named together with the folder that was searched, and a file locked by another program (for example a CSV open in Excel) gets advice instead of Python's `[Errno ...]` text, and a failed run no longer leaves an empty output folder. Found by the new system tests, following the Unit 5 feedback on friendly messages.
- The FastAPI test client now uses `httpx2` instead of `httpx`, which Starlette 1.11 deprecated (development dependency only).
- `evaluator.evaluate_run()` replaces four copies of the same evaluation set-up code in the CLI, the benchmark and the tests.
- SRS v0.3: definitions and limits for the false-positive rate and the two parity checks.

## [0.3.0] - 2026-12-22 (Unit 6: integration, evaluation and deployment)

### Added
- Local review service (FastAPI on 127.0.0.1, session token, SQLite store, keyboard decisions with timing) and `final_matches.csv` (FR-06, NFR-02, NFR-05).
- SHA-256 hash-chained audit log and `verify-log` (FR-05).
- Settings file and `TRANSLIT_DEDUP_*` environment variables, validated at start-up; keyed HMAC-SHA256 pseudonymized exports.
- `bench`, `calibrate` and `review-stats` commands; `docs/DEPLOYMENT.md`; `constraints.txt` for the offline wheelhouse.

### Changed
- The matcher keeps only pairs that can still reach the review threshold: peak memory at 50,000 records fell from 2,856 MB to 650 MB with identical results (NFR-01, NFR-04).
- Encryption at rest moved from Fernet to full-disk encryption (SRS v0.2).

### Fixed
- Benchmarks ran about three times slower in background processes on Windows; sizes now run in the foreground process by default (`--isolate` keeps the old mode).
- `--help` listed an internal command as `==SUPPRESS==`.

## [0.2.0] - 2026-12-15 (Unit 5: core algorithm)

### Added
- SoftTFIDF full-name similarity combined with Levenshtein (FR-04), with white-box and black-box unit tests.
- Branch protection on `main` and Dependabot.

### Changed
- Pairs that cannot reach the review threshold skip the full-name scoring step (NFR-01).

## [0.1.0] - 2026-12-07 (Unit 4: first working prototype)

### Added
- Ingestion gate, normalizer, multi-pass blocker, matcher, adjudicator, generator and evaluator (FR-01 to FR-05, FR-07, FR-08).
- GitHub Actions CI with ruff and pytest.

## [0.0.1] - 2026-12-01 (Unit 3: design baseline)

### Added
- SRS, architecture and repository structure.
