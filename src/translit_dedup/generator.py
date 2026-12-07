"""Module 7: synthetic registry generator (FR-07).

Creates two partner registries (A and B) of fictional people, plus a ground-truth
file listing which A record and which B record are the same person. No real
beneficiary data is used anywhere in this project.

Variants are injected in two independent ways, so the evaluation does not simply
test the normalizer's rules against themselves:

  * spelling variants: a different common romanization of the same Arabic name
    (some of which the normalizer's rules do NOT cover, e.g. Khaled / Khalid);
  * clerical typos: a random deleted, swapped or replaced letter, which no rule covers.

The generator also adds a few rows that the ingestion gate must quarantine
(missing consent, missing names) and a few formula-injection cells to sanitize.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

# Each inner list holds common Latin spellings of one Arabic name.
MALE_NAMES = [
    ["Muhammad", "Mohammed", "Mohamed", "Mohammad"], ["Ahmad", "Ahmed"],
    ["Mahmoud", "Mahmud", "Mahmood"], ["Mustafa", "Moustafa", "Mostafa"],
    ["Yusuf", "Youssef", "Yousef"], ["Omar", "Umar"],
    ["Hussein", "Husain", "Hussain", "Hosein"], ["Hassan", "Hasan"], ["Khaled", "Khalid"],
    ["Abdullah", "Abdallah", "Abd Allah"],
    ["Abdulrahman", "Abdel Rahman", "Abd al-Rahman", "Abdurrahman"],
    ["Ibrahim", "Ebrahim"], ["Ali", "Aly"], ["Saleh", "Salih"], ["Othman", "Uthman", "Osman"],
    ["Bilal"], ["Tariq", "Tarek", "Tarik"], ["Walid", "Waleed"], ["Samir", "Sameer"],
    ["Jamal", "Gamal"], ["Rami"], ["Fadi"], ["Ziad", "Ziyad"], ["Nabil", "Nabeel"],
]
FEMALE_NAMES = [
    ["Fatima", "Fatimah", "Fatma"], ["Aisha", "Aysha", "Aicha"], ["Maryam", "Mariam", "Mariem"],
    ["Zainab", "Zaynab", "Zeinab"], ["Khadija", "Khadijah", "Khadeeja"], ["Nour", "Noor", "Nur"],
    ["Huda", "Houda", "Hoda"], ["Layla", "Leila", "Laila"], ["Amina", "Aminah", "Ameena"],
    ["Rania"], ["Salma", "Selma"], ["Hiba", "Heba"], ["Rasha"], ["Dina", "Deena"],
    ["Yasmin", "Yasmine", "Yasmeen"], ["Samira", "Sameera"], ["Lina", "Leena"], ["Rim", "Reem"],
]
FAMILY_NAMES = [
    ["Al-Hassan", "El-Hassan", "Al Hassan", "Alhassan"], ["Al-Masri", "El-Masri", "Almasri"],
    ["Al-Sayed", "El Sayed", "Elsayed"], ["Al-Khatib", "El-Khatib", "Alkhatib"],
    ["Al-Halabi", "Halabi"], ["Darwish", "Darweesh"], ["Shaheen", "Shahin"],
    ["Kassem", "Qasim", "Qassem"], ["Nasser", "Nasir", "Naser"], ["Haddad", "Hadad"],
    ["Hamdan"], ["Mansour", "Mansur"], ["Al-Ahmad", "Al Ahmed"], ["Suleiman", "Sulaiman"],
    ["Youssef", "Yusuf"], ["Al-Najjar", "Najjar"], ["Abu Bakr", "Abubakr"],
    ["Al-Rashid", "Ar-Rashid", "Rashid"], ["Khalil", "Khaleel"], ["Hijazi", "Hejazi"],
]
LOCALITIES = ["Gaziantep", "Kilis", "Hatay", "Sanliurfa", "Adana", "Mersin"]

COLUMNS = ["record_id", "given_name", "father_name", "family_name", "sex", "dob",
           "locality", "consent_verified"]


@dataclass
class Person:
    given: list[str]
    father: list[str]
    family: list[str]
    sex: str
    dob: date
    locality: str


def _random_person(rng: random.Random) -> Person:
    sex = rng.choice("MF")
    given = rng.choice(MALE_NAMES if sex == "M" else FEMALE_NAMES)
    start = date(1950, 1, 1)
    dob = start + timedelta(days=rng.randrange((date(2015, 12, 31) - start).days))
    return Person(given, rng.choice(MALE_NAMES), rng.choice(FAMILY_NAMES), sex, dob,
                  rng.choice(LOCALITIES))


def _typo(rng: random.Random, word: str) -> str:
    """One clerical error: delete, swap or replace a letter (not the first one)."""
    if len(word) < 4:
        return word
    i = rng.randrange(1, len(word) - 1)
    kind = rng.choice(["delete", "swap", "replace"])
    if kind == "delete":
        return word[:i] + word[i + 1:]
    if kind == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    return word[:i] + rng.choice("abdeghiklmnorstuyz") + word[i + 1:]


def _row(record_id: str, given: str, father: str, family: str, p: Person, dob: str) -> dict:
    return {"record_id": record_id, "given_name": given, "father_name": father,
            "family_name": family, "sex": p.sex, "dob": dob, "locality": p.locality,
            "consent_verified": "true"}


def generate(n: int = 1000, overlap: float = 0.3, p_variant: float = 0.6,
             p_typo: float = 0.15, seed: int = 42):
    """Return (registry_a, registry_b, truth).

    n          number of people registered by partner A
    overlap    share of A's people who registered again with partner B
    p_variant  chance that B's clerk picks a (possibly) different spelling per name field
    p_typo     chance of one clerical typo in B's copy of a duplicate
    """
    rng = random.Random(seed)
    people_a = [_random_person(rng) for _ in range(n)]
    duplicates = rng.sample(range(n), int(n * overlap))
    people_b_only = [_random_person(rng) for _ in range(n - len(duplicates))]

    registry_a = []
    for i, p in enumerate(people_a, start=1):
        registry_a.append(_row(f"A-{i:05d}", rng.choice(p.given), rng.choice(p.father),
                               rng.choice(p.family), p, p.dob.isoformat()))

    b_rows: list[tuple[dict, int | None, str]] = []  # (row, index in A or None, variant type)
    for idx in duplicates:
        p, a = people_a[idx], registry_a[idx]
        names = []
        for field_name, variants in (("given_name", p.given), ("father_name", p.father),
                                     ("family_name", p.family)):
            names.append(rng.choice(variants) if rng.random() < p_variant else a[field_name])
        variant_type = "spelling_variant" if names != [a["given_name"], a["father_name"],
                                                       a["family_name"]] else "same_spelling"
        if rng.random() < p_typo:
            k = rng.randrange(3)
            names[k] = _typo(rng, names[k])
            variant_type = "typo"
        roll = rng.random()
        if roll < 0.15:
            dob = f"01/01/{p.dob.year}"  # year known only
        elif roll < 0.20 and p.dob.day <= 12:
            dob = f"{p.dob.month:02d}/{p.dob.day:02d}/{p.dob.year}"  # day/month swapped
        else:
            dob = f"{p.dob.day:02d}/{p.dob.month:02d}/{p.dob.year}"
        b_rows.append((_row("", *names, p, dob), idx, variant_type))
    for p in people_b_only:
        b_rows.append((_row("", rng.choice(p.given), rng.choice(p.father),
                            rng.choice(p.family), p, p.dob.strftime("%d/%m/%Y")), None, ""))

    rng.shuffle(b_rows)
    registry_b, truth = [], []
    for j, (row, idx, variant_type) in enumerate(b_rows, start=1):
        row["record_id"] = f"B-{j:05d}"
        registry_b.append(row)
        if idx is not None:
            truth.append({"id_a": registry_a[idx]["record_id"], "id_b": row["record_id"],
                          "variant_type": variant_type})

    _add_problem_rows(rng, registry_a)
    _add_problem_rows(rng, registry_b)
    return registry_a, registry_b, truth


def _add_problem_rows(rng: random.Random, registry: list[dict]) -> None:
    """Corrupt about 2% of rows so the ingestion gate has work to do."""
    for row in rng.sample(registry, max(1, len(registry) // 100)):
        row["consent_verified"] = "false"
    for row in rng.sample(registry, max(1, len(registry) // 200)):
        row["family_name"] = ""
    for row in rng.sample(registry, max(1, len(registry) // 200)):
        row["locality"] = "=HYPERLINK(\"http://example.invalid\")"


def write_csv(rows: list[dict], path: str | Path, columns: list[str] | None = None) -> None:
    columns = columns or list(rows[0].keys())
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def write_dataset(out_dir: str | Path, **kwargs) -> tuple[Path, Path, Path]:
    """Generate and save registry_a.csv, registry_b.csv and truth.csv."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    registry_a, registry_b, truth = generate(**kwargs)
    paths = (out / "registry_a.csv", out / "registry_b.csv", out / "truth.csv")
    write_csv(registry_a, paths[0], COLUMNS)
    write_csv(registry_b, paths[1], COLUMNS)
    write_csv(truth, paths[2], ["id_a", "id_b", "variant_type"])
    return paths
