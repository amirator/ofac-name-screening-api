"""Scripted damage applied to real SDN names. Seeded, so every run makes the same queries.

These are synthetic edits on real names, not observed real-world misspellings.
"""
from __future__ import annotations

import random

from .normalise import LEGAL_PHRASES, LEGAL_TOKENS, LEGAL_WORDS, reorder_individual

ACCENTS = {"a": "á", "e": "é", "i": "í", "o": "ó", "u": "ü", "n": "ñ", "c": "ç",
           "A": "Á", "E": "É", "I": "Í", "O": "Ó", "U": "Ü", "N": "Ñ", "C": "Ç"}
LETTERS = "abcdefghijklmnopqrstuvwxyz"
DAMAGE_TYPES = ["word_order", "drop_token", "typo", "diacritic", "alias"]


def display_form(raw: str, individual: bool) -> str:
    """How a person would type the name: given names first for individuals."""
    return reorder_individual(raw) if individual else raw.strip()


LEADING_FORMS = sorted((src for src, _ in LEGAL_PHRASES), key=len, reverse=True)


def word_order(name: str, rng: random.Random) -> str | None:
    """Individuals: surname moved to the front ("AL-SHARIF Sa'd Abdullah").
    Entities: a leading legal form moves to the end as one unit ("SBERBANK JOINT STOCK COMPANY");
    otherwise the first word moves to the end."""
    toks = name.split()
    if len(toks) < 2:
        return None
    low = name.lower()
    for form in LEADING_FORMS:
        if low.startswith(form + " "):
            n = len(form.split())
            if len(toks) - n >= 1:
                return " ".join(toks[n:] + toks[:n])
    return " ".join(toks[1:] + toks[:1])


def surname_first(name: str, rng: random.Random) -> str | None:
    toks = name.split()
    return " ".join(toks[-1:] + toks[:-1]) if len(toks) >= 2 else None


def drop_token(name: str, rng: random.Random) -> str | None:
    toks = name.split()
    # Only distinctive words count: legal-form words (LIMITED, COMPANY, JSC ...) are never
    # dropped, and the name must keep at least two distinctive words after the drop.
    eligible = [i for i, t in enumerate(toks)
                if t.lower().strip(".,") not in LEGAL_TOKENS | LEGAL_WORDS and any(c.isalpha() for c in t)]
    if len(eligible) < 3:
        return None
    i = rng.choice(eligible[1:])  # keep the first distinctive word
    return " ".join(toks[:i] + toks[i + 1 :])


def typo(name: str, rng: random.Random) -> str | None:
    toks = name.split()
    eligible = [i for i, t in enumerate(toks) if len(t) >= 4 and t.isalpha()]
    if not eligible:
        return None
    i = rng.choice(eligible)
    t = toks[i]
    p = rng.randrange(1, len(t))
    op = rng.choice(["sub", "del", "ins", "swap"])
    upper = t.isupper()
    ch = rng.choice(LETTERS)
    ch = ch.upper() if upper else ch
    if op == "sub":
        ch = next(c for c in (ch, "q", "z") if c.lower() != t[p].lower())
        ch = ch.upper() if upper else ch
        t2 = t[:p] + ch + t[p + 1 :]
    elif op == "del":
        t2 = t[:p] + t[p + 1 :]
    elif op == "ins":
        t2 = t[:p] + ch + t[p:]
    else:
        p = min(p, len(t) - 2)
        t2 = t[:p] + t[p + 1] + t[p] + t[p + 2 :] if t[p] != t[p + 1] else t[:p] + ch + t[p + 1 :]
    toks[i] = t2
    return " ".join(toks)


def diacritic(name: str, rng: random.Random) -> str | None:
    """The OFAC CSV is plain ASCII, so the damage adds accents (e.g. MUNOZ -> MUÑOZ)."""
    pos = [i for i, c in enumerate(name) if c in ACCENTS]
    if not pos:
        return None
    chosen = rng.sample(pos, k=min(2, len(pos)))
    chars = list(name)
    for i in chosen:
        chars[i] = ACCENTS[chars[i]]
    return "".join(chars)


FUNCS = {"word_order": word_order, "surname_first": surname_first, "drop_token": drop_token, "typo": typo, "diacritic": diacritic}
