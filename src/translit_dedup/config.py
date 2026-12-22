"""Settings for linkage runs and the review service (configuration management).

Values are resolved in this order; a later source overrides an earlier one:

  1. built-in defaults (the dataclass below);
  2. a TOML file: ``translit-dedup.toml`` in the working folder, or the file named
     by the ``TRANSLIT_DEDUP_CONFIG`` environment variable;
  3. environment variables ``TRANSLIT_DEDUP_UPPER``, ``_LOWER``, ``_HOST``, ``_PORT``
     and ``_TOKEN``;
  4. command-line flags (applied in cli.py).

Secrets stay out of files: the pseudonym key (``TRANSLIT_DEDUP_PSEUDONYM_KEY``) can
only come from the environment, and a settings file that contains it is rejected,
because a key stored next to the outputs would protect nothing.

Every value is checked before use, so a bad setting stops the program with a clear
message instead of producing wrong matches. The review service may listen only on
the loopback interface (NFR-05): a host such as 0.0.0.0 would expose beneficiary
names to the local network, so it is rejected.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from .adjudicator import LOWER, UPPER

ENV_PREFIX = "TRANSLIT_DEDUP_"
DEFAULT_FILE = "translit-dedup.toml"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
MIN_TOKEN_LENGTH = 16
SECRET_ONLY_IN_ENV = "pseudonym_key"

_TYPES = {"upper": float, "lower": float, "host": str, "port": int, "token": str}


@dataclass(frozen=True)
class Settings:
    upper: float = UPPER          # auto-match threshold (inclusive)
    lower: float = LOWER          # human-review threshold (inclusive)
    host: str = "127.0.0.1"       # review service address: loopback only
    port: int = 8765              # review service port
    token: str | None = None      # None: a new random token for every review session
    pseudonym_key: str | None = field(default=None, repr=False)  # environment only

    def validated(self) -> Settings:
        if not 0 <= self.lower <= self.upper <= 1:
            raise ValueError("thresholds must satisfy 0 <= lower <= upper <= 1")
        if self.host not in LOOPBACK_HOSTS:
            raise ValueError(f"host {self.host!r} is not a loopback address; the review "
                             "service must listen on 127.0.0.1 only (NFR-05)")
        if not 1024 <= self.port <= 65535:
            raise ValueError("port must be between 1024 and 65535")
        if self.token is not None and len(self.token) < MIN_TOKEN_LENGTH:
            raise ValueError(f"the session token must be at least {MIN_TOKEN_LENGTH} characters")
        if self.pseudonym_key is not None and len(self.pseudonym_key) < MIN_TOKEN_LENGTH:
            raise ValueError(f"the pseudonym key must be at least {MIN_TOKEN_LENGTH} characters")
        return self

    def with_overrides(self, **values: object) -> Settings:
        """Apply command-line flags; flags left at None keep the current value."""
        return replace(self, **{k: v for k, v in values.items() if v is not None}).validated()


def load(path: str | Path | None = None, environ: Mapping[str, str] | None = None) -> Settings:
    """Build the settings from defaults, the TOML file and the environment."""
    environ = os.environ if environ is None else environ
    named = path or environ.get(ENV_PREFIX + "CONFIG")
    file = Path(named or DEFAULT_FILE)
    values: dict[str, object] = {}

    if file.is_file():
        with file.open("rb") as handle:
            data = tomllib.load(handle)
        if SECRET_ONLY_IN_ENV in data:
            raise ValueError(f"{file.name}: put the pseudonym key in the environment variable "
                             f"{ENV_PREFIX}PSEUDONYM_KEY, not in a file")
        unknown = sorted(set(data) - set(_TYPES))
        if unknown:
            raise ValueError(f"{file.name}: unknown settings: {', '.join(unknown)}")
        values.update(data)
    elif named:
        raise ValueError(f"configuration file not found: {file}")

    for name in _TYPES:
        raw = environ.get(ENV_PREFIX + name.upper())
        if raw:
            values[name] = raw
    key = environ.get(ENV_PREFIX + "PSEUDONYM_KEY")

    try:
        typed = {name: _TYPES[name](value) for name, value in values.items()}
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid setting: {exc}") from exc
    return Settings(**typed, pseudonym_key=key or None).validated()
