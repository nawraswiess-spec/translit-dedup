# Maintenance Plan

How translit-dedup is kept correct, secure and useful after deployment on offline field laptops. Requirement IDs refer to `docs/SRS.md`; release history is in `CHANGELOG.md`; installation is in `docs/DEPLOYMENT.md`.

## 1. Types of maintenance

| Type | What it means here | Examples from this project |
|---|---|---|
| Corrective | Fix a defect found in use or in testing | `--help` showed `==SUPPRESS==` and peak memory reached 2.9 GB at 50,000 records (both fixed in v0.3.0); error messages showed Python's `[Errno 2]` text (found by the system tests, fixed in v0.4.0) |
| Adaptive | Keep working when the environment changes | Starlette deprecated `httpx` for its test client (moved to `httpx2` in v0.4.0); Windows Smart App Control blocked `cryptography` (encryption moved to BitLocker); new Python versions; a partner sending a new CSV layout |
| Perfective | Improve features or usability from feedback | False-positive rate and parity reporting (v0.4.0); repeated evaluation code merged into one function (v0.4.0); a warning when fathers' names differ, from the Unit 6 review session (v0.4.0) |
| Preventive | Lower the chance of future failures | Pinned versions in `constraints.txt`; Dependabot; the 85% coverage gate; acceptance tests per requirement; Windows CI job; regular audit-log checks |

## 2. Schedule

| When | Check | Tool | Who |
|---|---|---|---|
| After every review session | Audit log intact; decisions and time per decision | `verify-log`, `review-stats` | Data officer |
| Every pull request | Linux: lint, all tests, coverage at least 85%. Windows: all tests with the pinned versions | GitHub Actions | Maintainer |
| Weekly | Dependency update pull requests | Dependabot | Maintainer |
| Monthly | Known vulnerabilities in the pinned versions | `pip-audit -r constraints.txt` (on a connected machine) | Maintainer |
| Quarterly, or when a new partner joins | Thresholds against a labelled pilot sample; accuracy and speed | `calibrate`, `bench`, `run --truth` | Maintainer and data officer |
| Each release | Full acceptance run, including the slow NFR-01 test | `pytest -m acceptance -v` | Maintainer |
| Yearly | Supported Python versions (add the new one, drop one at end of life) | CI matrix, `pyproject.toml` | Maintainer |

## 3. Bug reports and enhancement requests

1. **Report.** Open a GitHub issue with the *Bug report* or *Enhancement request* template. Never paste beneficiary names or real records; describe the problem with synthetic examples or record IDs only.
2. **Triage** within one week: label `bug`, `enhancement`, `security` or `data-format`, and set a severity:
   - S1: wrong merges, data exposure or a crash during registration; fixed first, as a patch release;
   - S2: wrong output in some cases, with a workaround;
   - S3: cosmetic, or a feature request.
3. **Branch.** `fix/<issue>` or `feature/<issue>` from `development`; for an S1 fix, `hotfix/<issue>` from `main`, merged back into `development` afterwards.
4. **Test first.** A bug fix starts with a test that fails on the bug (the Unit 7 acceptance tests were written this way).
5. **Pull request** with the checklist in `.github/pull_request_template.md`. The required CI checks must pass before merging into `main`.
6. **Release.** Version number by Semantic Versioning (see `CHANGELOG.md`), changelog entry, annotated tag, GitHub Release, then a new offline wheelhouse built with `constraints.txt`.

## 4. Version control and configuration management

- **Under version control:** code, tests, the SRS, deployment guide, this plan, `constraints.txt`, the CI workflow and `translit-dedup.example.toml`. Every change reaches `main` through a pull request whose required CI checks have passed, so each release can be rebuilt exactly from its tag. With one maintainer, the maintainer checks each pull request against the checklist in `.github/pull_request_template.md`.
- **Never in the repository:** beneficiary data, run outputs, `review.db`, the real `translit-dedup.toml`, the pseudonym key and session tokens (`.gitignore` excludes them).
- **Pinned dependencies:** the wheelhouse is built only from the versions in `constraints.txt`. Dependabot proposes updates; an update is accepted only when CI passes on both Linux (latest versions) and Windows (pinned versions). A new major version of `rapidfuzz`, which computes the similarity scores, must also give byte-identical `matches.csv` and `review_queue.csv` files in `bench` before and after the update; otherwise the change in results is recorded in `CHANGELOG.md` before release.
- **Rollback:** keep the previous release's wheelhouse. To go back, reinstall it: `pip install --no-index --find-links wheelhouse-0.3.0 translit-dedup==0.3.0`. v0.4.0 did not change the CSV or audit-log formats, so run folders stay readable after a rollback to v0.3.0; a release that changes them must say so in the changelog.

## 5. Risks after deployment

| Risk | Likelihood | Impact | Mitigation | Contingency |
|---|---|---|---|---|
| Security flaw in a dependency | Medium | High | Pinned versions, Dependabot, monthly `pip-audit` | Patch release with the fixed version; rebuild the wheelhouse |
| Laptop lost or stolen | Medium | High | Full-disk encryption required (`docs/DEPLOYMENT.md`); pseudonym key only in the environment | Report as a data breach under the partner agreement; rotate the pseudonym key |
| Partner CSV layout or encoding changes | High | Medium | Schema check rejects the file with a clear message; quarantine with reasons | Map the new layout in a `data-format` issue; patch release |
| Thresholds drift on real names | Medium | High | Quarterly calibration on a labelled pilot sample; review band catches uncertain pairs | Lower the auto-match share by raising `upper` in the settings file until recalibrated |
| Caseworker merges relatives (different fathers' names) | Medium | High | Warning on the review screen when fathers' names differ; training; spot checks with `review-stats` | Correct `final_matches.csv` by hand and record the correction; the audit log keeps the original decision |
| Audit log altered or damaged | Low | High | Hash chain; `verify-log` after each session; backups | Restore the last verified copy; rerun the affected session |
| Only one maintainer | High | Medium | Documentation (README, SRS, DEPLOYMENT, this plan), tests per requirement | Hand-over through the repository; a second maintainer reviews pull requests |
