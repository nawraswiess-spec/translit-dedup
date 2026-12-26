import pytest

from translit_dedup.ingestion import ingest_rows, read_registry, sanitize_cell, write_quarantine

pytestmark = pytest.mark.unit


def row(**overrides):
    base = {"record_id": "A-1", "given_name": "Omar", "father_name": "Ali",
            "family_name": "Haddad", "sex": "M", "dob": "1990-05-02", "locality": "Kilis",
            "consent_verified": "true"}
    base.update(overrides)
    return base


def test_valid_row_is_accepted():
    result = ingest_rows([row()])
    assert len(result.accepted) == 1 and not result.quarantined


@pytest.mark.parametrize("overrides, reason", [
    ({"consent_verified": "false"}, "no verified consent"),
    ({"consent_verified": ""}, "no verified consent"),
    ({"family_name": ""}, "missing given or family name"),
    ({"sex": "X"}, "sex must be M or F"),
    ({"dob": "not a date"}, "unreadable date of birth"),
    ({"record_id": ""}, "missing record_id"),
])
def test_invalid_rows_are_quarantined_with_reason(overrides, reason):
    result = ingest_rows([row(**overrides)])
    assert not result.accepted
    assert result.quarantined[0]["reason"] == reason


def test_duplicate_record_id_is_quarantined():
    result = ingest_rows([row(), row()])
    assert len(result.accepted) == 1
    assert result.quarantined[0]["reason"] == "duplicate record_id"


def test_formula_characters_are_stripped():
    assert sanitize_cell("=HYPERLINK(1)") == ("HYPERLINK(1)", True)
    assert sanitize_cell("+-@Omar") == ("Omar", True)
    assert sanitize_cell("Omar") == ("Omar", False)
    result = ingest_rows([row(locality="=cmd")])
    assert result.accepted[0]["locality"] == "cmd" and result.sanitized_cells == 1


def test_read_registry_rejects_missing_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("record_id,given_name\nA-1,Omar\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required columns"):
        read_registry(path)


def test_read_and_quarantine_round_trip(tmp_path):
    path = tmp_path / "reg.csv"
    header = ",".join(row().keys())
    lines = [header, ",".join(row().values()), ",".join(row(record_id="A-2",
                                                            consent_verified="no").values())]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = read_registry(path)
    assert len(result.accepted) == 1 and result.quarantined[0]["line"] == "3"
    write_quarantine(result.quarantined, tmp_path / "q.csv")
    assert "no verified consent" in (tmp_path / "q.csv").read_text(encoding="utf-8")
