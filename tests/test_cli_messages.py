"""Unit tests for the messages the command-line tool shows when something goes wrong
(Unit 7). Errors must read as plain instructions, not Python internals."""

import pytest

from translit_dedup import cli

pytestmark = pytest.mark.unit


def test_missing_file_message_names_the_file_and_the_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["run", "partner_a.csv", "partner_b.csv"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("Error: file or folder not found: partner_a.csv")
    assert str(tmp_path) in err and "[Errno" not in err
    assert not (tmp_path / "out").exists()      # no empty output folder is left behind


def test_file_locked_by_another_program_gives_advice(tmp_path, monkeypatch, capsys):
    def locked(*args, **kwargs):
        raise PermissionError(13, "Permission denied", "out/matches.csv")

    monkeypatch.setattr(cli.pipeline, "run", locked)
    assert cli.main(["run", "a.csv", "b.csv"]) == 1
    err = capsys.readouterr().err
    assert "cannot open out/matches.csv" in err and "Excel" in err and "[Errno" not in err
