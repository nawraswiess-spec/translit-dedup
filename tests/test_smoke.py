"""Smoke test: the package installs and imports. Keeps CI meaningful from day one."""

import pytest

import translit_dedup

pytestmark = pytest.mark.unit


def test_package_has_version():
    assert translit_dedup.__version__ == "0.4.0"
