# Deployment and Configuration Guide (v0.3.0, Unit 6)

translit-dedup links beneficiary registries that contain personal data, so it is deployed
to run **entirely on one field laptop with no network connection**. Nothing is sent to a
server or a cloud service, and the review screen is reachable only from the same laptop.

## 1. Deployment options considered

| Option | Advantages | Drawbacks in a humanitarian field office | Decision |
|---|---|---|---|
| Offline install on the field laptop (Python wheels from a "wheelhouse") | Works without internet; data never leaves the device; one person can install it | Each laptop is set up by hand; updates travel on USB | **Selected** |
| Docker container on the laptop | Same environment everywhere; easy rollback to an older image | Docker Desktop needs administrator rights, virtualization and about 2 GB of disk; often not allowed on managed UN or NGO laptops | Alternative for offices that already run Docker |
| On-premise server in the country office | Several caseworkers can share one queue | Needs a server, an administrator and a secured local network; the review service would have to leave loopback (NFR-05) | Future work |
| Cloud platform | Scales easily; managed backups | Needs connectivity; sends beneficiary data to a third party, which data-protection rules for humanitarian data advise against | Rejected |

## 2. System prerequisites

| Item | Requirement |
|---|---|
| Operating system | Windows 10 or 11 (64-bit), or a recent Linux; tested in CI on Ubuntu, used on Windows 11 |
| Python | 3.11 or later (CI tests 3.12 and 3.14) |
| Memory and CPU | 8 GB RAM, quad-core CPU (the NFR-01 reference laptop) |
| Disk | Full-disk encryption switched on (BitLocker on Windows); about 200 MB for Python and the packages |
| Browser | Any current browser (Edge, Chrome, Firefox) for the review screen |
| Runtime packages | `rapidfuzz`, `fastapi`, `uvicorn` and their dependencies (installed from the wheelhouse) |
| Development only | `pytest`, `pytest-cov`, `ruff`, `httpx2` (`pip install -e ".[dev]"`) |

**Power saving.** Windows slows down background processes to save power. On the test laptop
(Intel Core i7-1165G7) the same 20,000-record run took 28.6 s as a background process and
9.8 s in the foreground, so start batch runs and benchmarks in a visible terminal window, on
mains power.

**Application control (Smart App Control).** On the development laptop, Windows Smart App
Control blocks some compiled Python modules. `rapidfuzz` then falls back to its pure-Python
code automatically (slower, still inside the NFR-01 time limit). The `cryptography` library
cannot load at all, which is why encryption at rest uses BitLocker instead of Fernet (see
`docs/SRS.md`, change log). FastAPI and uvicorn load normally.

## 3. Settings and environment variables

Values are resolved in this order; later ones win: built-in defaults, then the settings file,
then environment variables, then command-line flags. Every value is checked at start-up, and
a wrong value stops the program with a message.

| Setting | Settings file key | Environment variable | Flag | Default |
|---|---|---|---|---|
| Settings file location | - | `TRANSLIT_DEDUP_CONFIG` | `--config` | `translit-dedup.toml` in the working folder |
| Auto-match threshold | `upper` | `TRANSLIT_DEDUP_UPPER` | `--upper` | 0.92 |
| Review threshold | `lower` | `TRANSLIT_DEDUP_LOWER` | `--lower` | 0.75 |
| Review service address | `host` | `TRANSLIT_DEDUP_HOST` | - | 127.0.0.1 (loopback only; other addresses are refused) |
| Review service port | `port` | `TRANSLIT_DEDUP_PORT` | `--port` | 8765 |
| Session token | `token` | `TRANSLIT_DEDUP_TOKEN` | - | a new random token every session |
| Pseudonym key (secret) | not allowed in the file | `TRANSLIT_DEDUP_PSEUDONYM_KEY` | - | none: no pseudonymized files |
| rapidfuzz backend | - | `RAPIDFUZZ_IMPLEMENTATION` (`cpp` or `python`) | - | automatic |

`translit-dedup.example.toml` in the repository shows the file format. The real
`translit-dedup.toml` is excluded by `.gitignore`.

## 4. Build the wheelhouse (on a connected machine)

Build on the same operating system and Python version as the field laptops, because some
dependencies ship compiled wheels. Build against `constraints.txt`, which freezes the exact
package versions the test suite passed with. Without it, `pip` takes the newest version that
`pyproject.toml` allows: in Unit 6 an unpinned build picked `rapidfuzz` 4.0.1 although the
tests had run with 3.14.7, so a field laptop would have run a version nobody had tested.

```
git clone https://github.com/nawraswiess-spec/translit-dedup.git
cd translit-dedup
git checkout v0.3.0
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest                       # all tests must pass first
.venv\Scripts\python -m pip freeze --exclude-editable > constraints.txt   # only when versions change
.venv\Scripts\python -m pip wheel . --wheel-dir wheelhouse -c constraints.txt
Get-FileHash wheelhouse\*.whl -Algorithm SHA256 | Format-Table Hash, Path -AutoSize | Out-File SHA256SUMS.txt
```

`constraints.txt` is committed with the release, so the same tag always gives the same bundle.
`pip wheel` builds the translit-dedup wheel and downloads a wheel for every runtime
dependency into `wheelhouse\`. Copy that folder and `SHA256SUMS.txt` to the field laptop on an
encrypted USB drive.

## 5. Install on the field laptop (offline)

```
py -3.14 -m venv C:\translit-dedup\.venv
C:\translit-dedup\.venv\Scripts\python -m pip install --no-index --find-links E:\wheelhouse translit-dedup
C:\translit-dedup\.venv\Scripts\translit-dedup --version
C:\translit-dedup\.venv\Scripts\translit-dedup demo --n 1000 --out C:\translit-dedup\selftest
```

`--no-index` stops pip from looking for the internet; it installs only from the wheelhouse.
Compare the files with `SHA256SUMS.txt` (`Get-FileHash`) before installing. The self-test
should report 100% blocking recall and an F1 around 0.99.

Set the pseudonym key once per user account (generate it on the laptop, never send it by email):

```
python -c "import secrets; print(secrets.token_urlsafe(32))"
setx TRANSLIT_DEDUP_PSEUDONYM_KEY "<paste the key>"
```

## 6. Operate

```
translit-dedup run partner_a.csv partner_b.csv --out runs\2026-12-21
translit-dedup review runs\2026-12-21          # opens the review screen in the browser
translit-dedup review-stats runs\2026-12-21    # decisions and time per decision
translit-dedup verify-log runs\2026-12-21\audit_log.jsonl
```

The interactive API description at `http://127.0.0.1:8765/docs` loads its scripts from the
internet, so it stays blank on an offline laptop; the review screen itself needs no internet.

Outputs in the run folder: `quarantine.csv`, `matches.csv`, `review_queue.csv` (holds names:
stays on the laptop), `review.db`, `final_matches.csv`, `audit_log.jsonl`, and, when a key is
set, `matches_pseudonymized.csv` and `final_matches_pseudonymized.csv` (the files to share).

## 7. Update and roll back

Every release is a Git tag with a GitHub Release (`v0.1.0`, `v0.2.0`, `v0.3.0`). To update,
build a new wheelhouse from the new tag and install it with `--upgrade`. To roll back,
reinstall from the previous tag's wheelhouse. Run folders and audit logs are not changed by
an update.
