# Transliteration-Aware Beneficiary Deduplication for Humanitarian Registration

[![CI](https://github.com/nawraswiess-spec/translit-dedup/actions/workflows/ci.yml/badge.svg?branch=development)](https://github.com/nawraswiess-spec/translit-dedup/actions/workflows/ci.yml)

MSIT 5910 Capstone Project (University of the People, AY2027-T2): offline probabilistic record linkage for Arabic-to-Latin humanitarian beneficiary registries.

The system links two partner NGO registries (CSV) on a local field laptop without cloud services. It checks schema and consent at ingestion, normalizes Arabic-to-Latin name variants, reduces comparisons with blocking, scores candidate pairs with Jaro-Winkler, Levenshtein, and SoftTFIDF, and routes uncertain pairs to a caseworker for review.

## Repository Structure

| Folder | Contents |
|---|---|
| `src/` | Pipeline and evaluation modules (from Unit 5) |
| `tests/` | Unit and benchmark tests (from Unit 5) |
| `docs/` | Requirements (`SRS.md`) and ethics specifications |
| `design/` | Architecture diagram (SVG and PNG) |

## Branching Model

- `main`: reviewed milestone releases only
- `development`: integration branch
- `feature/*`: one change per branch, merged into `development` through a pull request

Commits use conventional prefixes (`chore:`, `docs:`, `design:`, `feat:`, `test:`). Requirement IDs from `docs/SRS.md` (FR-01 to FR-08, NFR-01 to NFR-05) appear in commit messages and pull request titles for traceability.

## Continuous Integration

GitHub Actions (`.github/workflows/ci.yml`) runs on every pull request into `development` or `main` and on every push to them. It installs the package on Python 3.12 and 3.14, checks code style with `ruff`, and runs the `pytest` suite with a coverage gate of 85%. A pull request is merged only when these checks pass.

## Status

Unit 3: architecture, module design, and requirements complete. Implementation starts in Unit 5; security controls (session tokens, Fernet encryption at rest, hash-chained audit log) are planned for Unit 6.

## Data

No real beneficiary data is stored in this repository. Evaluation uses synthetic registries, and `data/*.csv` is excluded by `.gitignore`.

## License

MIT (see `LICENSE`).
