"""Smoke test: the package installs and imports. Keeps CI meaningful from day one."""

import translit_dedup


def test_package_has_version():
    assert translit_dedup.__version__ == "0.1.0"
