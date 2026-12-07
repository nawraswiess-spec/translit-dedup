from translit_dedup.matcher import WEIGHTS, compare, dob_similarity, score_pairs
from translit_dedup.normalizer import BirthDate


def test_weights_sum_to_one():
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9


def test_same_person_with_variant_spelling_scores_high(make_record):
    a = make_record("A-1", "Mohammed", "Ahmed", "El-Hassan")
    b = make_record("B-1", "Muhammad", "Ahmad", "Al Hassan", dob="14/03/1987")
    assert compare(a, b).score >= 0.95


def test_different_people_score_low(make_record):
    a = make_record("A-1", "Mohammed", "Ahmed", "El-Hassan")
    b = make_record("B-1", "Fatima", "Omar", "Darwish", sex="F", dob="2001-06-30")
    assert compare(a, b).score < 0.5


def test_sex_mismatch_lowers_score(make_record):
    a = make_record("A-1", "Nour", "Ali", "Haddad", sex="F")
    same = make_record("B-1", "Nour", "Ali", "Haddad", sex="F")
    other = make_record("B-2", "Nour", "Ali", "Haddad", sex="M")
    assert compare(a, other).score < compare(a, same).score


def test_dob_similarity_levels():
    full = BirthDate(1987, 3, 14)
    assert dob_similarity(full, BirthDate(1987, 3, 14)) == 1.0
    assert dob_similarity(full, BirthDate(1987)) == 0.85
    assert dob_similarity(full, BirthDate(1987, 14, 3)) == 0.8
    assert dob_similarity(full, BirthDate(1987, 5, 1)) == 0.6
    assert dob_similarity(full, BirthDate(1988, 3, 14)) == 0.4
    assert dob_similarity(full, BirthDate(1990)) == 0.0
    assert dob_similarity(full, BirthDate(None)) == 0.5


def test_score_pairs_sorted_high_to_low(make_record):
    a = {"A-1": make_record("A-1", "Omar", "Ali", "Haddad")}
    b = {"B-1": make_record("B-1", "Umar", "Ali", "Hadad"),
         "B-2": make_record("B-2", "Omar", "Ali", "Mansour", dob="1999")}
    scored = score_pairs({("A-1", "B-1"), ("A-1", "B-2")}, a, b)
    assert [p.id_b for p in scored] == ["B-1", "B-2"]
