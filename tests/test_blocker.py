import pytest

from translit_dedup.blocker import BlockingResult, block

pytestmark = pytest.mark.unit


def test_transliteration_variants_share_a_block(make_record):
    a = [make_record("A-1", "Mohammed", "Ahmed", "El-Hassan")]
    b = [make_record("B-1", "Muhammad", "Ahmad", "Al Hassan", dob="14/03/1987"),
         make_record("B-2", "Fatima", "Omar", "Darwish", sex="F", dob="2001-01-05")]
    result = block(a, b)
    assert ("A-1", "B-1") in result.pairs
    assert ("A-1", "B-2") not in result.pairs
    assert result.possible_pairs == 2


def test_typo_in_family_name_is_caught_by_another_pass(make_record):
    a = [make_record("A-1", "Khaled", "Ali", "Shaheen")]
    b = [make_record("B-1", "Khalid", "Ali", "Xhaheen")]  # family-name pass fails
    assert ("A-1", "B-1") in block(a, b).pairs


def test_year_window_limits_prefix_pass(make_record):
    a = [make_record("A-1", "Omar", "Ali", "Haddad", dob="1980")]
    b = [make_record("B-1", "Omar", "Sami", "Khalil", dob="1995")]
    assert block(a, b).pairs == set()


def test_reduction_ratio():
    assert BlockingResult(set(), 0, {}).reduction_ratio == 1.0
    assert BlockingResult({("a", "b")}, 4, {}).reduction_ratio == 0.75


def test_unknown_birth_year_still_compared_on_prefix(make_record):
    a = [make_record("A-1", "Omar", "Ali", "Haddad", dob=""),
         make_record("A-2", "Omar", "Sami", "Khalil", dob="1990")]
    b = [make_record("B-1", "Omar", "Jamal", "Mansour", dob="1990"),
         make_record("B-2", "Omar", "Rami", "Darwish", dob="")]
    pairs = block(a, b).pairs
    assert {("A-1", "B-1"), ("A-1", "B-2"), ("A-2", "B-1"), ("A-2", "B-2")} <= pairs
