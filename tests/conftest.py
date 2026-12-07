import pytest

from translit_dedup.normalizer import normalize_record


@pytest.fixture
def make_record():
    """Build a normalized record for blocker and matcher tests."""
    def _make(record_id, given, father, family, sex="M", dob="1987-03-14", locality="Kilis"):
        return normalize_record({"record_id": record_id, "given_name": given,
                                 "father_name": father, "family_name": family, "sex": sex,
                                 "dob": dob, "locality": locality})
    return _make
