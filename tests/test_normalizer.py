import pytest

from translit_dedup.normalizer import (
    BirthDate,
    normalize_name,
    normalize_record,
    parse_dob,
    skeleton,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("variants", [
    ["Mohammed", "Muhammad", "Mohamed", "Mohammad"],
    ["Hussein", "Husain", "Hussain", "Hosein"],
    ["Layla", "Leila", "Laila"],
    ["Al-Hassan", "El-Hassan", "Al Hassan", "Alhassan"],
    ["Al-Sayed", "El Sayed", "Elsayed"],
    ["Abdullah", "Abdallah", "Abd Allah"],
    ["Abdulrahman", "Abdel Rahman", "Abd al-Rahman"],
    ["Jamal", "Gamal"],
])
def test_common_variants_collapse_to_one_form(variants):
    assert len({normalize_name(v) for v in variants}) == 1


def test_rules_do_not_cover_every_variant():
    # Documented limitation: the scorer, not the normalizer, handles these.
    assert normalize_name("Khaled") != normalize_name("Khalid")


def test_name_starting_with_el_and_a_vowel_is_not_treated_as_an_article():
    assert not normalize_name("Elias").startswith("al")


def test_ghassan_is_not_changed_to_j():
    assert normalize_name("Ghassan").startswith("gh")


def test_baseline_mode_only_cleans():
    assert normalize_name("  Mohammed-Ali ", apply_rules=False) == "mohammed ali"
    assert normalize_name("") == ""
    assert normalize_name(None) == ""


def test_skeleton_drops_article_and_vowels():
    assert skeleton("alhasan") == "hsn"
    assert skeleton("muhamad") == "mhmd"
    assert skeleton("") == ""


@pytest.mark.parametrize("raw, expected", [
    ("1987-03-14", BirthDate(1987, 3, 14)),
    ("14/03/1987", BirthDate(1987, 3, 14)),
    ("01/01/1987", BirthDate(1987)),   # placeholder date keeps the year only
    ("1987", BirthDate(1987)),
    ("31/13/1987", BirthDate(None)),
    ("unknown", BirthDate(None)),
    ("", BirthDate(None)),
])
def test_parse_dob(raw, expected):
    assert parse_dob(raw) == expected


def test_normalize_record_keeps_raw_fields():
    record = {"record_id": "A-1", "given_name": "Mohammed", "father_name": "Ahmed",
              "family_name": "El-Hassan", "sex": "m", "dob": "1987", "locality": " Kilis "}
    out = normalize_record(record)
    assert out["given_name"] == "Mohammed"
    assert out["n_given_name"] == "muhamad"
    assert out["n_family_name"] == "alhasan"
    assert out["n_sex"] == "M" and out["n_locality"] == "kilis"
