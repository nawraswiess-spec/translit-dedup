import pytest

from translit_dedup.matcher import WEIGHTS, compare, dob_similarity, score_pairs
from translit_dedup.normalizer import BirthDate

pytestmark = pytest.mark.unit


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


# --- Unit 5: SoftTFIDF in the matcher ----------------------------------------

def test_softtfidf_never_lowers_the_full_name_score(make_record):
    """Regression test: SoftTFIDF on its own lowered recall, so it may only add evidence."""
    from translit_dedup.softtfidf import SoftTfIdf

    a = make_record("A-1", "Youssef", "Khaled", "Al-Najjar")
    b = make_record("B-1", "Yuuf", "Khalid", "Najjar")          # typo below the threshold
    soft = SoftTfIdf([a["n_full_name"], b["n_full_name"]])
    with_soft = compare(a, b, soft)
    without = compare(a, b)
    assert with_soft.components["full_name"] >= without.components["full_name"]
    assert with_soft.score >= without.score


def test_pruning_skips_only_pairs_that_cannot_reach_review(make_record):
    from translit_dedup.softtfidf import SoftTfIdf

    near = (make_record("A-1", "Mohammed", "Ahmed", "Haddad"),
            make_record("B-1", "Haddad", "Mohammed", "Ahmed"))   # same person, reordered
    far = (make_record("A-2", "Mohammed", "Ahmed", "Haddad"),
           make_record("B-2", "Fatima", "Omar", "Darwish", sex="F", dob="2001-06-30"))
    soft = SoftTfIdf(r["n_full_name"] for pair in (near, far) for r in pair)
    assert compare(*near, soft, prune_below=0.75) == compare(*near, soft)
    pruned = compare(*far, soft, prune_below=0.75)
    assert pruned.score < 0.75
    assert pruned.score <= compare(*far, soft).score


def test_dropping_low_pairs_changes_no_decision(tmp_path):
    """Unit 6 memory fix: pairs below the review threshold are not kept, yet the
    auto-matches and the review queue stay exactly the same."""
    from translit_dedup import generator
    from translit_dedup.adjudicator import route
    from translit_dedup.blocker import block
    from translit_dedup.normalizer import normalize_record
    from translit_dedup.softtfidf import SoftTfIdf

    registry_a, registry_b, _ = generator.generate(n=400, seed=9)
    keep = [r for r in registry_a + registry_b if r["family_name"]]
    a = [normalize_record(r) for r in keep if r["record_id"].startswith("A")]
    b = [normalize_record(r) for r in keep if r["record_id"].startswith("B")]
    by_a = {r["record_id"]: r for r in a}
    by_b = {r["record_id"]: r for r in b}
    candidates = block(a, b).pairs
    soft = SoftTfIdf(r["n_full_name"] for r in a + b)
    everything = score_pairs(candidates, by_a, by_b, soft)
    kept = score_pairs(candidates, by_a, by_b, soft, prune_below=0.75)
    assert len(kept) < len(everything) / 5
    assert all(p.score >= 0.75 for p in kept)
    full, lean = route(everything), route(kept)
    assert [(p.id_a, p.id_b) for p in lean.matches] == [(p.id_a, p.id_b) for p in full.matches]
    assert [(p.id_a, p.id_b) for p in lean.review] == [(p.id_a, p.id_b) for p in full.review]
