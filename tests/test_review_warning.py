"""Unit tests for the father's-name warning on the review screen (Unit 7).

In the Unit 6 review session, five of the six wrong "same person" decisions were on
pairs whose fathers' names differed; the page now warns about such pairs."""

import pytest

from translit_dedup.api import FATHER_WARNING_BELOW, explain

pytestmark = pytest.mark.unit


def pair(father_a, father_b):
    base = {"given_name": "Mohammed", "family_name": "Al-Hassan", "sex": "M",
            "dob": "1987-03-14", "locality": "Kilis"}
    return {"pair_id": 1, "id_a": "A-1", "id_b": "B-1", "score": 0.81,
            "record_a": {**base, "father_name": father_a},
            "record_b": {**base, "given_name": "Muhammad", "father_name": father_b}}


@pytest.mark.parametrize("father_a, father_b, warned", [
    ("Ahmad", "Omar", True),          # different fathers: likely cousins or namesakes
    ("Mohammed", "Mahmoud", True),    # similar letters, different names
    ("Ahmad", "Ahmed", False),        # spelling variant of the same name
    ("Ibrahim", "Ebrahim", False),
    ("Ahmad", "", False),             # missing on one side: nothing to compare
])
def test_warning_only_when_fathers_names_differ(father_a, father_b, warned):
    view = explain(pair(father_a, father_b))
    assert bool(view["warnings"]) is warned
    if warned:
        assert view["warnings"][0]["field"] == "father_name"
        father = next(f for f in view["fields"] if f["field"] == "father_name")
        assert father["similarity"] < FATHER_WARNING_BELOW
