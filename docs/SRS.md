# Software Requirements Specification (SRS) - v0.4 (Unit 8)

**Project:** Transliteration-Aware Beneficiary Deduplication for Humanitarian Registration  
**Course:** MSIT 5910 Capstone Project, University of the People (AY2027-T2)

This file mirrors Section 1.3 of the Unit 3 design document. Requirement IDs are referenced in commit messages and pull request titles so every change can be traced to a requirement.

## 1. Functional Requirements

- **FR-01:** ingestion.py shall validate incoming CSV schemas, strip leading formula characters (=, +, -, @), and quarantine rows lacking consent_verified=true.
- **FR-02:** normalizer.py shall standardize Arabic-to-Latin spelling variants, prefixes (Al-/El-), and date formats into canonical comparison fields.
- **FR-03:** blocker.py shall partition canonicalized records into multi-pass blocks using canonical phonetic codes, name prefixes, and birth-year windows to avoid all-pairs comparison.
- **FR-04:** matcher.py shall compute weighted similarity scores across name and demographic fields using Jaro-Winkler, Levenshtein, and SoftTFIDF.
- **FR-05:** adjudicator.py shall classify pairs into auto-match, gray-zone review, and non-match tiers, recording decisions in an append-only audit log in which each entry carries the SHA-256 hash of the previous one (audit.py; checked with `verify-log`).
- **FR-06:** api.py shall serve gray-zone pairs over a local FastAPI interface (127.0.0.1) so caseworkers can confirm or reject matches.
- **FR-07:** generator.py shall produce synthetic partner CSV registries containing controlled Arabic-to-Latin transliteration variants (including variants outside normalizer rules) and ground-truth labels.
- **FR-08:** evaluator.py shall compute precision, recall, F1-score, blocking recall, and per-group recall and false-positive rate parity against ground-truth synthetic labels. (Definitions and acceptance limits: change log v0.3.)

## 2. Non-Functional Requirements

Numeric targets were measured in Unit 6 (benchmark and timed review session) and are checked by the Unit 7 acceptance tests (`tests/test_acceptance.py`, one test per requirement).

- **NFR-01 (Performance):** Process two 10,000-record partner registries in under 60 seconds on an offline laptop with 8 GB RAM and a quad-core CPU, driving the multi-pass blocking design in blocker.py to avoid O(n²) pairwise comparisons.
- **NFR-02 (Usability):** Enable a caseworker to adjudicate a gray-zone pair in under 15 seconds on average, measured by timing review across 50 gray-zone pairs in Unit 6, driving a single-queue FastAPI review view in api.py displaying side-by-side raw and canonical fields.
- **NFR-03 (Reliability):** Quarantine all malformed or unconsented input rows without unhandled pipeline exceptions (verified via Unit 5 unit tests), driving the upfront schema/consent gate and isolated Quarantine store in ingestion.py.
- **NFR-04 (Scalability):** Maintain blocking recall above 98% as combined registry size scales from 5,000 to 50,000 records, driving multi-pass blocking with canonical phonetic codes, name prefixes, and birth-year windows in blocker.py.
- **NFR-05 (Security):** Reject all unauthenticated API requests and omit raw beneficiary names from final output files, driving 127.0.0.1 loopback binding, per-session API tokens, full-disk encryption at rest (BitLocker; see change log), and keyed pseudonymized output identifiers.

## 3. Traceability: Modules to Requirements

| Module | Requirements |
|---|---|
| `ingestion.py` | FR-01, NFR-03 |
| `normalizer.py` | FR-02 |
| `blocker.py` | FR-03, NFR-01, NFR-04 |
| `matcher.py` | FR-04 |
| `adjudicator.py` | FR-05, NFR-05 |
| `api.py` | FR-06, NFR-02, NFR-05 |
| `generator.py` | FR-07 |
| `evaluator.py` | FR-08 |
| `audit.py` (Unit 6) | FR-05, NFR-05 |
| `store.py` (Unit 6) | FR-06, NFR-02 |
| `config.py` (Unit 6) | NFR-05 |
| `bench.py` (Unit 6) | FR-08, NFR-01, NFR-04 |

Each requirement also has one acceptance test named after it in `tests/test_acceptance.py` (for example `test_FR08_evaluator_reports_error_rates_and_parity`), so `pytest -m acceptance -v` lists the requirements with their results.

## 4. Change Log

- **v0.2 (Unit 6):** NFR-05 originally named Fernet application-level encryption at rest. On the target Windows laptop, Smart App Control (an application control policy) blocks the compiled module of the `cryptography` library, so Fernet cannot run there. Encryption at rest is therefore provided by full-disk encryption (BitLocker), which also covers the input CSV files that Fernet would not have protected. The thresholds in FR-05 were checked with `translit-dedup calibrate` on a separate synthetic dataset (seed 7).
- **v0.3 (Unit 7):** FR-08 and Objective 2 of the Unit 3 report (F1 at least 0.90, false-positive rate at most 1.0%, recall and false-positive-rate parity) are made measurable. The definitions and limits below were fixed before the measurements were taken:
  - *False-positive rate (FPR)*: auto-matches that are not true pairs, divided by the non-matching pairs. Reported over all non-matching pairs of the two registries and, more strictly, over the non-matching pairs that survive blocking. Limit: at most 1.0% for both.
  - *Recall parity*: auto-match recall per variant type (same spelling, spelling variant, typo). Limit: highest minus lowest at most 5 percentage points.
  - *FPR parity*: a false positive joins two different people, so it has no variant type; pairs are grouped by whether registry A's family name carries the Arabic article (Al-, El-, Ar-, joined forms such as Alhassan). Limit: difference in post-blocking FPR at most 1 percentage point.
  - NFR-02 is a human measurement. The acceptance test checks that every decision's time is recorded and reported; the timed session itself is reported in the test summary report.
- **v0.4 (Unit 8):** No requirement or limit changed. The notes "planned for Unit 6" and "target pending Unit 6" were removed, because the hash-chained audit log was built in v0.3.0 and the targets were measured in Unit 6 and Unit 7 (see the release notes of v0.3.0 and v0.4.0).
