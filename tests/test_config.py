"""Unit tests for configuration management (config.py)."""

import pytest

from translit_dedup import config

pytestmark = pytest.mark.unit


def test_defaults_without_file_or_environment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = config.load(environ={})
    assert (s.upper, s.lower, s.host, s.port, s.token) == (0.92, 0.75, "127.0.0.1", 8765, None)


def test_file_then_environment_precedence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "translit-dedup.toml").write_text("upper = 0.94\nlower = 0.70\nport = 9000\n")
    s = config.load(environ={"TRANSLIT_DEDUP_LOWER": "0.72"})
    assert s.upper == 0.94          # from the file
    assert s.lower == 0.72          # the environment overrides the file
    assert s.port == 9000
    assert s.with_overrides(upper=0.96, lower=None).upper == 0.96   # a flag overrides both


def test_named_file_through_environment(tmp_path):
    named = tmp_path / "field-office.toml"
    named.write_text('host = "localhost"\n')
    assert config.load(environ={"TRANSLIT_DEDUP_CONFIG": str(named)}).host == "localhost"
    with pytest.raises(ValueError, match="not found"):
        config.load(tmp_path / "missing.toml", environ={})


@pytest.mark.parametrize("env, message", [
    ({"TRANSLIT_DEDUP_HOST": "0.0.0.0"}, "loopback"),              # NFR-05
    ({"TRANSLIT_DEDUP_UPPER": "0.6"}, "thresholds"),               # upper below lower
    ({"TRANSLIT_DEDUP_PORT": "80"}, "port"),
    ({"TRANSLIT_DEDUP_PORT": "eighty"}, "invalid setting"),
    ({"TRANSLIT_DEDUP_TOKEN": "short"}, "token"),
    ({"TRANSLIT_DEDUP_PSEUDONYM_KEY": "short"}, "pseudonym key"),
])
def test_bad_values_are_rejected(tmp_path, monkeypatch, env, message):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match=message):
        config.load(environ=env)


def test_unknown_setting_in_file_is_rejected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "translit-dedup.toml").write_text("uper = 0.9\n")      # typo
    with pytest.raises(ValueError, match="unknown settings: uper"):
        config.load(environ={})


def test_pseudonym_key_only_from_environment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    key = "k" * 32
    s = config.load(environ={"TRANSLIT_DEDUP_PSEUDONYM_KEY": key})
    assert s.pseudonym_key == key
    assert key not in repr(s)                                     # never printed
    (tmp_path / "translit-dedup.toml").write_text(f'pseudonym_key = "{key}"\n')
    with pytest.raises(ValueError, match="environment variable"):
        config.load(environ={})
