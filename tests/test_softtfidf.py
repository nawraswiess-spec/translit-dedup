"""Unit tests for SoftTFIDF (softtfidf.py).

White-box tests check the internal steps: tokenizing, IDF weights, vector
normalization and the similarity threshold. Black-box tests only look at the
score that comes out for name pairs a caseworker would recognize.
"""

import math

import pytest

from translit_dedup.matcher import levenshtein_similarity
from translit_dedup.softtfidf import THETA, SoftTfIdf, tokens

pytestmark = pytest.mark.unit

# A small corpus in which "muhamad" is very common and family names are rare.
CORPUS = [
    "muhamad ahmad hadad",
    "muhamad ali darwish",
    "muhamad umar khalil",
    "muhamad yusaf najar",
    "ahmad samir hadad",
    "fatima ali darwish",
]


@pytest.fixture
def model():
    return SoftTfIdf(CORPUS)


# --- white-box tests ---------------------------------------------------------

def test_tokens_drop_a_leading_article_but_keep_short_names():
    assert tokens("alnajar muhamad") == ["najar", "muhamad"]
    assert tokens("alaa ali") == ["alaa", "ali"]


def test_rare_token_gets_a_higher_idf_than_common_token(model):
    assert model.idf("khalil") > model.idf("hadad") > model.idf("muhamad")


def test_unseen_token_is_treated_as_rare(model):
    assert model.idf("zzz") == model.idf("khalil")


def test_vectors_have_unit_length(model):
    vec = model.vector("muhamad ahmad hadad")
    assert math.isclose(math.sqrt(sum(w * w for w in vec.values())), 1.0)
    assert model.vector("") == {}


def test_tokens_below_the_threshold_earn_nothing(model):
    assert model.similarity("ahmad", "samir") == 0.0
    assert THETA == 0.9


# --- black-box tests ---------------------------------------------------------

def test_identical_names_score_one(model):
    assert model.similarity("muhamad ahmad hadad", "muhamad ahmad hadad") == pytest.approx(1.0)


def test_empty_name_scores_zero(model):
    assert model.similarity("", "muhamad ahmad hadad") == 0.0


def test_score_is_symmetric(model):
    a, b = "muhamad ahmad hadad", "ahmad hadad"
    assert model.similarity(a, b) == pytest.approx(model.similarity(b, a))


@pytest.mark.parametrize("a, b, at_least", [
    ("hadad muhamad ahmad", "muhamad ahmad hadad", 0.99),    # name parts in another order
    ("muhamad ahmad alhadad", "muhamad ahmad hadad", 0.99),  # article on the family name
    ("muhamad hadad", "muhamad ahmad hadad", 0.75),          # father's name missing
])
def test_softtfidf_beats_levenshtein_on_token_level_variants(model, a, b, at_least):
    assert model.similarity(a, b) > levenshtein_similarity(a, b)
    assert model.similarity(a, b) >= at_least


def test_sharing_a_rare_name_counts_more_than_sharing_a_common_one(model):
    common_only = model.similarity("muhamad khalil", "muhamad darwish")
    rare_only = model.similarity("umar khalil", "samir khalil")
    assert rare_only > common_only
