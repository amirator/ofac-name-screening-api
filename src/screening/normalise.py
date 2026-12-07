"""Name normalisation shared by the list loader, the API and the evaluation.

Steps (order matters):
1. Reorder OFAC individual names written "SURNAME, Given Names" to "Given Names SURNAME".
2. Transliterate to ASCII (accents and non-Latin scripts) with Unidecode, then lower-case.
3. Turn "&" into "and", delete apostrophes, turn every other non-alphanumeric run into a space.
4. Correct one-edit typos in long legal-form words ("compayn" -> "company").
5. Canonicalise multi-word legal forms ("limited liability company" -> "llc") and drop
   legal-form tokens (llc, ltd, gmbh, sa, jsc, ...) and "the", unless that would leave nothing.
"""
from __future__ import annotations

import re

from rapidfuzz.distance import DamerauLevenshtein
from unidecode import unidecode

LEGAL_PHRASES: list[tuple[str, str]] = [
    ("obshchestvo s ogranichennoy otvetstvennostyu", "ooo"),
    ("publichnoe aktsionernoe obshchestvo", "pao"),
    ("aktsionernoe obshchestvo", "ao"),
    ("limited liability company", "llc"),
    ("limited liability partnership", "llp"),
    ("public limited company", "plc"),
    ("public joint stock company", "pjsc"),
    ("closed joint stock company", "cjsc"),
    ("open joint stock company", "ojsc"),
    ("joint stock company", "jsc"),
    ("sociedad anonima", "sa"),
    ("sa de cv", "sa"),
    ("s de rl de cv", "sa"),
    ("free zone establishment", "fze"),
    ("free zone company", "fzco"),
    ("private limited", "ltd"),
    ("company limited", "ltd"),
    ("co ltd", "ltd"),
    ("incorporated", "inc"),
    ("corporation", "corp"),
    ("limited", "ltd"),
    ("company", "co"),
]

LEGAL_TOKENS: frozenset[str] = frozenset(
    """llc llp lp plc ltd inc corp co pjsc cjsc ojsc jsc sa sas sarl srl spa bv nv ag gmbh kg
    oy ab ooo oao zao pao ao fze fzco fzc fzllc pte pty bhd sdn tov too ltda""".split()
)
STOP_TOKENS: frozenset[str] = frozenset({"the"})

# Words that only appear inside legal forms. A one-edit typo in one of these words of six or more
# letters ("compayn", "lmited") is corrected before the legal form is removed.
LEGAL_WORDS: frozenset[str] = frozenset(w for src, _ in LEGAL_PHRASES for w in src.split()) - {"de", "s"}
_LONG_LEGAL_WORDS = sorted(w for w in LEGAL_WORDS if len(w) >= 6)

# Transliterated Russian legal-form words are spelled many ways in the SDN list
# (OBSHCHESTVO / OBSHESTVO / OBSHTESTVO, OGRANICHENNOI / OGRANICHENNOY / ORGANICHENNOY ...).
_RU_LEGAL = re.compile(r"^(obs?h?c?h?t?estvo|o[rg]{2}anichenn\w*|otvets?t?vennost\w*|aktsionern\w*|publichnoe|zakrytoe|otkrytoe)$")

_SURNAME_FIRST = re.compile(r"^([^,]+),\s*(.+)$")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def reorder_individual(raw: str) -> str:
    """'MOHIESNEJAD, Khaled' -> 'Khaled MOHIESNEJAD' (only the first comma is used)."""
    m = _SURNAME_FIRST.match(raw.strip())
    if not m:
        return raw.strip()
    surname, given = m.group(1).strip(), m.group(2).strip()
    return f"{given} {surname}"


def _fix_legal_typos(tokens: list[str]) -> list[str]:
    out = []
    for t in tokens:
        if len(t) >= 6 and t not in LEGAL_WORDS:
            for w in _LONG_LEGAL_WORDS:
                if abs(len(w) - len(t)) <= 1 and DamerauLevenshtein.distance(t, w, score_cutoff=1) <= 1:
                    t = w
                    break
        out.append(t)
    return out


def _canonical_legal(padded: str) -> str:
    for src, dst in LEGAL_PHRASES:
        padded = padded.replace(f" {src} ", f" {dst} ")
    return padded


def normalise(raw: str, *, individual: bool = False) -> str:
    """Return the normalised form used for matching. Empty input gives ''."""
    if not raw:
        return ""
    text = reorder_individual(raw) if individual else raw
    text = unidecode(text).lower()
    text = text.replace("&", " and ").replace("'", "").replace("\u2019", "")
    text = _NON_ALNUM.sub(" ", text).strip()
    if not text:
        return ""
    padded = _canonical_legal(" " + " ".join(_fix_legal_typos(text.split())) + " ")
    tokens = padded.split()
    tokens = [t for i, t in enumerate(tokens)
              if not _RU_LEGAL.match(t)
              and not (t == "s" and i + 1 < len(tokens) and tokens[i + 1].startswith(("ogr", "org")))]
    kept = [t for t in tokens if t not in LEGAL_TOKENS and t not in STOP_TOKENS]
    return " ".join(kept if kept else tokens)


def sorted_key(norm: str) -> str:
    """Order-insensitive key: the normalised tokens sorted alphabetically."""
    return " ".join(sorted(norm.split()))
