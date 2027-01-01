# Initial Requirements and Ethical Safeguards (Unit 3 Baseline)
- Scope: Offline CSV ingestion, Arabic-to-Latin normalization, phonetic blocking, probabilistic scoring, and local FastAPI queue.
- Consent and Lawful Basis: Requires verified intake consent (consent_verified=true) and bilateral partner Data-Sharing Agreement authorization.
- Security Controls (Unit 3 plan): Fernet (AES-128-CBC + HMAC-SHA256) at-rest encryption, session-token authentication, and append-only hash-chained audit logs.

## Status (v0.5.0)

This file keeps the Unit 3 baseline unchanged; the current requirements are in [SRS.md](SRS.md).

- Session-token authentication and the SHA-256 hash-chained audit log were built in v0.3.0 (`api.py`, `audit.py`, `verify-log`).
- Encryption at rest uses full-disk encryption (BitLocker) instead of Fernet, because the application control policy of the target Windows laptop blocks the `cryptography` library (SRS change log v0.2). Output identifiers can be pseudonymized with a keyed HMAC-SHA256 hash.
- The consent gate and the offline scope are unchanged.
