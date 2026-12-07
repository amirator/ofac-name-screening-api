"""Candidate index and scoring.

Candidate generation: TF-IDF weighted character trigrams of every normalised list name, stored
as an L2-normalised sparse matrix. A query is compared (cosine) with all rows in one sparse
product and only the top-K rows are scored with RapidFuzz. Exact and phonetic keys are looked
up in dictionaries, so those rules never depend on the trigram shortlist.

Scoring rules (the highest one wins and is reported as `rule`):
- exact:        normalised tokens equal, ignoring order                    -> 100
- token_sort:   RapidFuzz token_sort_ratio                                  -> 0-100
- token_subset: RapidFuzz token_set_ratio x 0.9, only when the shorter
                name has >= 2 tokens and >= 60% of the longer name's tokens
                (a dropped or added middle name)                            -> capped at 90
- phonetic:     same Metaphone key for every token, ignoring order,
                >= 2 tokens. OFF by default: the evaluation measured it and
                it added false alerts for very little recall (see README)   -> 90
Names of 4 characters or fewer on either side (acronyms such as "PKK") can only match exactly.
"""
from __future__ import annotations

import math
import time
from collections import defaultdict
from dataclasses import dataclass

import jellyfish
import numpy as np
from rapidfuzz import fuzz, process
from scipy import sparse

from .lists import NameRecord, SanctionsList
from .normalise import sorted_key

SUBSET_WEIGHT = 0.9
PHONETIC_SCORE = 90.0
SHORT_LEN = 4
MIN_SUBSET_COVERAGE = 0.6


def subset_allowed(q: str, c: str) -> bool:
    a, b = len(q.split()), len(c.split())
    return min(a, b) >= 2 and min(a, b) / max(a, b) >= MIN_SUBSET_COVERAGE


def trigrams(norm: str) -> list[str]:
    s = f"  {norm} "
    return [s[i : i + 3] for i in range(len(s) - 2)]


def phonetic_key(norm: str) -> str:
    toks = norm.split()
    if len(toks) < 2:
        return ""
    return " ".join(sorted(jellyfish.metaphone(t) or t for t in toks))


@dataclass
class Hit:
    row: int
    score: float
    rule: str


def score_pair(q: str, c: str) -> tuple[float, str]:
    """Score one normalised query against one normalised list name (no dictionary rules)."""
    if len(q) <= SHORT_LEN or len(c) <= SHORT_LEN:
        return (100.0, "exact") if sorted_key(q) == sorted_key(c) else (0.0, "none")
    s_sort = fuzz.token_sort_ratio(q, c)
    best, rule = s_sort, "token_sort"
    if subset_allowed(q, c):
        s_sub = fuzz.token_set_ratio(q, c) * SUBSET_WEIGHT
        if s_sub > best:
            best, rule = s_sub, "token_subset"
    return float(best), rule


class Matcher:
    def __init__(self, sl: SanctionsList, top_k: int = 64, use_phonetic: bool = False):
        self.list = sl
        self.use_phonetic = use_phonetic
        self.top_k = top_k
        self.names: list[NameRecord] = sl.names
        self.norms = [n.norm for n in self.names]
        self.version = sl.version
        self._exact: dict[str, list[int]] = defaultdict(list)
        self._phon: dict[str, list[int]] = defaultdict(list)
        for i, n in enumerate(self.norms):
            self._exact[sorted_key(n)].append(i)
            pk = phonetic_key(n)
            if pk and len(n) > SHORT_LEN:
                self._phon[pk].append(i)
        self._build_index()

    # ---- index -------------------------------------------------------------------------
    def _build_index(self) -> None:
        vocab: dict[str, int] = {}
        rows, cols = [], []
        for r, n in enumerate(self.norms):
            for g in set(trigrams(n)):
                cols.append(vocab.setdefault(g, len(vocab)))
                rows.append(r)
        n_rows = len(self.norms)
        m = sparse.csr_matrix((np.ones(len(rows), dtype=np.float32), (rows, cols)), shape=(n_rows, len(vocab)))
        df = np.asarray((m > 0).sum(axis=0)).ravel()
        idf = np.log((1 + n_rows) / (1 + df)).astype(np.float32) + 1.0
        m = m.multiply(idf).tocsr()
        norms = np.sqrt(np.asarray(m.multiply(m).sum(axis=1)).ravel())
        norms[norms == 0] = 1.0
        m = sparse.diags(1.0 / norms).dot(m).tocsc()
        self._vocab, self._idf, self._m = vocab, idf, m

    def candidates(self, q: str) -> np.ndarray:
        grams = [self._vocab[g] for g in set(trigrams(q)) if g in self._vocab]
        if not grams:
            return np.empty(0, dtype=np.int64)
        w = self._idf[grams]
        w = w / math.sqrt(float((w * w).sum()) + 1e-12)
        sims = self._m[:, grams] @ w
        k = min(self.top_k, len(sims))
        top = np.argpartition(-sims, k - 1)[:k]
        return top[sims[top] > 0]

    # ---- scoring -----------------------------------------------------------------------
    def _dict_hits(self, q: str) -> list[Hit]:
        hits = [Hit(r, 100.0, "exact") for r in self._exact.get(sorted_key(q), [])]
        pk = phonetic_key(q) if self.use_phonetic else ""
        if pk and len(q) > SHORT_LEN:
            hits += [Hit(r, PHONETIC_SCORE, "phonetic") for r in self._phon.get(pk, [])]
        return hits

    def search(self, q: str, *, brute_force: bool = False) -> list[Hit]:
        """All scored hits for a normalised query, best first (one row may appear once)."""
        if not q:
            return []
        best: dict[int, Hit] = {}
        for h in self._dict_hits(q):
            if h.row not in best or h.score > best[h.row].score:
                best[h.row] = h
        rows = np.arange(len(self.norms)) if brute_force else self.candidates(q)
        if brute_force:
            # Vectorised RapidFuzz over the whole list, same rules as score_pair.
            s_sort = process.cdist([q], self.norms, scorer=fuzz.token_sort_ratio, workers=1)[0]
            s_set = process.cdist([q], self.norms, scorer=fuzz.token_set_ratio, workers=1)[0] * SUBSET_WEIGHT
            for r in np.flatnonzero(np.maximum(s_sort, s_set) >= 50):
                h = self._rule_from_scores(q, int(r), float(s_sort[r]), float(s_set[r]))
                if h and (h.row not in best or h.score > best[h.row].score):
                    best[h.row] = h
        else:
            for r in rows:
                s, rule = score_pair(q, self.norms[r])
                if rule != "none" and (int(r) not in best or s > best[int(r)].score):
                    best[int(r)] = Hit(int(r), s, rule)
        return sorted(best.values(), key=lambda h: (-h.score, h.row))

    def _rule_from_scores(self, q: str, r: int, s_sort: float, s_set: float) -> Hit | None:
        c = self.norms[r]
        if len(q) <= SHORT_LEN or len(c) <= SHORT_LEN:
            return None  # short names: exact only, already handled by the dictionary
        if subset_allowed(q, c) and s_set > s_sort:
            return Hit(r, s_set, "token_subset")
        return Hit(r, s_sort, "token_sort")

    def best_by_entity(self, q: str, *, limit: int = 5, brute_force: bool = False) -> list[dict]:
        """Best-scoring name per SDN entity, top `limit` entities."""
        out: dict[int, dict] = {}
        for h in self.search(q, brute_force=brute_force):
            rec = self.names[h.row]
            if rec.ent_num in out:
                continue
            out[rec.ent_num] = {"ent_num": rec.ent_num, "score": round(h.score, 2), "rule": h.rule, "row": h.row}
            if len(out) >= limit:
                break
        return list(out.values())


def timed(fn, *args, **kwargs):
    t0 = time.perf_counter()
    res = fn(*args, **kwargs)
    return res, (time.perf_counter() - t0) * 1000
