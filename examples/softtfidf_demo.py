"""Show where SoftTFIDF helps, next to plain Levenshtein (Unit 5, Part A output).

Run from the repository folder:  python examples/softtfidf_demo.py
"""

from translit_dedup.matcher import levenshtein_similarity
from translit_dedup.normalizer import normalize_name
from translit_dedup.softtfidf import SoftTfIdf

# IDF weights are learned from these names; "Mohammed" is common, family names are rare.
REGISTRY = ["Mohammed Ahmad Haddad", "Mohammed Ali Darwish", "Mohammed Omar Khalil",
            "Mohammed Youssef Najjar", "Ahmad Samir Haddad", "Fatima Ali Darwish"]

CASES = [
    ("Haddad Mohammed Ahmad", "Mohammed Ahmad Haddad", "same person, name parts reordered"),
    ("Mohammed Haddad", "Mohammed Ahmad Haddad", "same person, father's name missing"),
    ("Muhammad Ahmed Al-Haddad", "Mohammed Ahmad Haddad", "same person, spelling + article"),
    ("Mohammed Khalil", "Mohammed Darwish", "different people, share only 'Mohammed'"),
    ("Omar Khalil", "Samir Khalil", "different people, share a rare family name"),
]

model = SoftTfIdf(normalize_name(n) for n in REGISTRY)
print(f"{'Name A':26}{'Name B':24}{'SoftTFIDF':>10}{'Levenshtein':>13}  Case")
for a, b, note in CASES:
    na, nb = normalize_name(a), normalize_name(b)
    print(f"{a:26}{b:24}{model.similarity(na, nb):10.2f}"
          f"{levenshtein_similarity(na, nb):13.2f}  {note}")
