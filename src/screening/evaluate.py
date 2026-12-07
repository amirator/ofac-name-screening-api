"""Measure the matcher: recall on scripted damage to real SDN names, false alerts on real
non-sanctioned names, thresholds chosen on one half of the entities and tested on the other,
and the candidate index against a brute-force scan.

Run: python -m screening.evaluate   (writes reports/*.csv, reports/metrics.json, reports/thresholds.json)
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import random
import statistics
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .lists import SanctionsList, load_sdn
from .matcher import Matcher
from .normalise import normalise, sorted_key
from .perturb import DAMAGE_TYPES, FUNCS, display_form

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
REPORTS = ROOT / "reports"
SEED = 20261207
ALERT_BUDGET = 0.01  # policy: at most 1% of train non-sanctioned names sent to review or block
MAX_FALSE_BLOCK = 0.001  # policy: at most 0.1% of train non-sanctioned names auto-blocked
GRID = np.round(np.arange(50.0, 100.01, 0.5), 2)
TOP = 5

_M: Matcher | None = None
_M_PRIMARY: Matcher | None = None


def half(key: str) -> str:
    return "train" if int(hashlib.sha256(key.encode()).hexdigest(), 16) % 2 == 0 else "test"


def primary_only(sl: SanctionsList) -> SanctionsList:
    return SanctionsList(sl.entities, [n for n in sl.names if n.name_type == "primary"], dict(sl.version))


# ---- query sets -------------------------------------------------------------------------
def positive_queries(sl: SanctionsList) -> pd.DataFrame:
    rng = random.Random(SEED)
    by_ent: dict[int, list] = {}
    for n in sl.names:
        by_ent.setdefault(n.ent_num, []).append(n)
    rows = []
    for ent_num in sorted(sl.entities):
        e = sl.entities[ent_num]
        if e.sdn_type not in ("individual", "entity"):
            continue
        prim = [n for n in by_ent.get(ent_num, []) if n.name_type == "primary"]
        if not prim or len(prim[0].norm) <= 4:
            continue
        base = display_form(prim[0].raw, e.sdn_type == "individual")
        split = half(str(ent_num))
        for dtype in DAMAGE_TYPES:
            if dtype == "alias":
                akas = [n for n in by_ent[ent_num] if n.name_type != "primary" and len(n.norm) > 4]
                if not akas:
                    continue
                q = display_form(rng.choice(akas).raw, e.sdn_type == "individual")
            elif dtype == "word_order" and e.sdn_type == "individual":
                q = FUNCS["surname_first"](base, rng)
            else:
                q = FUNCS[dtype](base, rng)
            if q:
                rows.append({"ent_num": ent_num, "sdn_type": e.sdn_type, "split": split,
                             "damage": dtype, "original": base, "query": q})
    return pd.DataFrame(rows)


def negative_queries() -> pd.DataFrame:
    fulton = json.loads((RAW / "fulton_vendor_names.json").read_text())
    rows = [{"source": "fulton_vendors", "query": r["vendor_legal_name"].strip()} for r in fulton
            if r.get("vendor_legal_name", "").strip()]
    for f in ("legislators-current.csv", "legislators-historical.csv"):
        df = pd.read_csv(RAW / f, dtype=str, keep_default_na=False)
        for _, r in df.iterrows():
            name = " ".join(x for x in (r["first_name"], r["middle_name"], r["last_name"]) if x.strip())
            if name:
                rows.append({"source": "congress", "query": name})
    neg = pd.DataFrame(rows)
    neg["norm"] = neg["query"].map(normalise)
    neg = neg[neg["norm"] != ""].drop_duplicates(["source", "norm"]).reset_index(drop=True)
    neg["split"] = neg["norm"].map(half)
    return neg


# ---- scoring (parallel) -----------------------------------------------------------------
def _init(primary: bool, phonetic: bool = False):
    global _M, _M_PRIMARY
    sl = load_sdn(RAW)
    _M = Matcher(sl, use_phonetic=phonetic)
    if primary:
        _M_PRIMARY = Matcher(primary_only(sl))


def _score(args):
    q, src_ent, use_primary, brute = args
    m = _M_PRIMARY if use_primary else _M
    norm = normalise(q)
    t0 = time.perf_counter()
    res = m.best_by_entity(norm, limit=TOP, brute_force=brute)
    ms = (time.perf_counter() - t0) * 1000
    top = res[0] if res else None
    src = next((r for r in res if r["ent_num"] == src_ent), None)
    same = [i for i in m._exact.get(sorted_key(norm), []) if m.norms[i] == norm]  # order-sensitive exact
    return {
        "norm": norm,
        "top_score": top["score"] if top else 0.0,
        "top_ent": top["ent_num"] if top else None,
        "top_rule": top["rule"] if top else "none",
        "top_name": m.names[top["row"]].raw if top else "",
        "src_score": src["score"] if src else 0.0,
        "src_rule": src["rule"] if src else "none",
        "exact_hit": bool(same),
        "exact_src": src_ent is not None and any(m.names[i].ent_num == src_ent for i in same),
        "ms": ms,
    }


def run_scoring(items: list[tuple], procs: int, primary: bool = False, phonetic: bool = False) -> pd.DataFrame:
    with mp.get_context("fork").Pool(procs, initializer=_init, initargs=(primary, phonetic)) as pool:
        out = pool.map(_score, items, chunksize=256)
    return pd.DataFrame(out)


# ---- metrics ----------------------------------------------------------------------------
def recall_at(pos: pd.DataFrame, t: float) -> float:
    return float((pos["src_score"] >= t).mean()) if len(pos) else float("nan")


def rate_at(neg: pd.DataFrame, lo: float, hi: float = 1e9) -> float:
    return float(((neg["top_score"] >= lo) & (neg["top_score"] < hi)).mean()) if len(neg) else float("nan")


def choose_thresholds(pos_tr: pd.DataFrame, neg_tr: pd.DataFrame) -> dict:
    """Review = lowest threshold whose train false-alert rate is within the alert budget;
    block = lowest threshold at or above it whose train false-block rate is <= 0.1%.
    Positives are not used to pick thresholds; their train recall is reported alongside."""
    ok = [t for t in GRID if rate_at(neg_tr, t) <= ALERT_BUDGET]
    review = float(min(ok)) if ok else 100.0
    blk = [t for t in GRID if t >= review and rate_at(neg_tr, t) <= MAX_FALSE_BLOCK]
    block = float(min(blk)) if blk else 100.0
    return {"review": review, "block": block, "alert_budget": ALERT_BUDGET,
            "max_false_block_rate": MAX_FALSE_BLOCK, "chosen_on": "train half (entity- and name-hash split)"}


def summarise(pos: pd.DataFrame, neg: pd.DataFrame, th: dict) -> dict:
    r, b = th["review"], th["block"]
    out: dict = {"positives": {}, "negatives": {}}
    for d, g in [("all", pos)] + list(pos.groupby("damage")):
        out["positives"][d] = {
            "n": int(len(g)),
            "recall_review_or_block": round(recall_at(g, r), 4),
            "recall_block": round(recall_at(g, b), 4),
            "recall_exact_baseline": round(float(g["exact_src"].mean()), 4),
            "flagged_any_entity": round(float((g["top_score"] >= r).mean()), 4),
        }
    for s, g in [("all", neg)] + list(neg.groupby("source")):
        out["negatives"][s] = {
            "n": int(len(g)),
            "false_review_rate": round(rate_at(g, r, b), 4),
            "false_block_rate": round(rate_at(g, b), 4),
            "false_alert_rate": round(rate_at(g, r), 4),
            "exact_baseline_alert_rate": round(float(g["exact_hit"].mean()), 4),
        }
    return out


def pct(v, p):
    return round(float(np.percentile(v, p)), 3)


def main(procs: int = 4) -> None:
    REPORTS.mkdir(exist_ok=True)
    t_start = time.time()
    sl = load_sdn(RAW)
    pos = positive_queries(sl)
    neg = negative_queries()
    print(f"positives {len(pos):,}  negatives {len(neg):,}", flush=True)

    pos = pd.concat([pos.reset_index(drop=True),
                     run_scoring([(q, e, False, False) for q, e in zip(pos["query"], pos["ent_num"])], procs)], axis=1)
    neg = pd.concat([neg.reset_index(drop=True),
                     run_scoring([(q, None, False, False) for q in neg["query"]], procs)], axis=1)
    alias = pos[pos["damage"] == "alias"].reset_index(drop=True)
    alias_primary = run_scoring([(q, e, True, False) for q, e in zip(alias["query"], alias["ent_num"])], procs, primary=True)
    print("scored", flush=True)

    pos_tr, neg_tr = pos[pos.split == "train"], neg[neg.split == "train"]
    test_pos, test_neg = pos[pos.split == "test"], neg[neg.split == "test"]
    th = choose_thresholds(pos_tr, neg_tr)
    (REPORTS / "thresholds.json").write_text(json.dumps(th, indent=2))
    summary: dict = {"train": summarise(pos_tr, neg_tr, th), "test": summarise(test_pos, test_neg, th)}

    tmask = (alias["split"] == "test").to_numpy()
    summary["alias_without_alt_csv"] = {
        "n_test": int(tmask.sum()),
        "recall_review_or_block_full_list": round(float((alias.loc[tmask, "src_score"] >= th["review"]).mean()), 4),
        "recall_review_or_block_primary_names_only": round(
            float((alias_primary.loc[tmask, "src_score"] >= th["review"]).mean()), 4),
    }
    caught = test_pos[test_pos["src_score"] >= th["review"]]
    summary["rules_on_caught_test_positives"] = {k: int(v) for k, v in caught["src_rule"].value_counts().items()}

    sweep = pd.DataFrame({"threshold": GRID,
                          "recall_test": [recall_at(test_pos, t) for t in GRID],
                          "false_alert_test": [rate_at(test_neg, t) for t in GRID],
                          "recall_train": [recall_at(pos_tr, t) for t in GRID],
                          "false_alert_train": [rate_at(neg_tr, t) for t in GRID]})
    sweep.to_csv(REPORTS / "threshold_sweep.csv", index=False)

    # Ablation: the same pipeline with the phonetic (Metaphone) rule switched on.
    pp = pd.concat([pos[["split", "damage"]].reset_index(drop=True),
                    run_scoring([(q, e, False, False) for q, e in zip(pos["query"], pos["ent_num"])], procs, phonetic=True)], axis=1)
    pn = pd.concat([neg[["split", "source"]].reset_index(drop=True),
                    run_scoring([(q, None, False, False) for q in neg["query"]], procs, phonetic=True)], axis=1)
    th_p = choose_thresholds(pp[pp.split == "train"], pn[pn.split == "train"])
    ab = summarise(pp[pp.split == "test"], pn[pn.split == "test"], th_p)
    summary["ablation_phonetic_on"] = {
        "thresholds": {"review": th_p["review"], "block": th_p["block"]},
        "test_recall_review_or_block": ab["positives"]["all"]["recall_review_or_block"],
        "test_recall_block": ab["positives"]["all"]["recall_block"],
        "test_false_alert_rate": ab["negatives"]["all"]["false_alert_rate"],
        "test_false_block_rate": ab["negatives"]["all"]["false_block_rate"],
    }

    # Brute-force reference on a fixed random sample of test queries.
    ps = test_pos.sample(n=min(1500, len(test_pos)), random_state=SEED).reset_index(drop=True)
    ns = test_neg.sample(n=min(1500, len(test_neg)), random_state=SEED).reset_index(drop=True)
    bp = run_scoring([(q, e, False, True) for q, e in zip(ps["query"], ps["ent_num"])], procs)
    bn = run_scoring([(q, None, False, True) for q in ns["query"]], procs)

    def dec(s):
        return np.where(s >= th["block"], "block", np.where(s >= th["review"], "review", "clear"))

    summary["index_vs_brute_force"] = {
        "sample_positives": int(len(ps)), "sample_negatives": int(len(ns)),
        "recall_index": round(recall_at(ps, th["review"]), 4),
        "recall_brute_force": round(recall_at(bp, th["review"]), 4),
        "false_alert_index": round(rate_at(ns, th["review"]), 4),
        "false_alert_brute_force": round(rate_at(bn, th["review"]), 4),
        "decision_agreement": round(float(np.mean(np.concatenate([
            dec(ps["top_score"].to_numpy()) == dec(bp["top_score"].to_numpy()),
            dec(ns["top_score"].to_numpy()) == dec(bn["top_score"].to_numpy())]))), 4),
    }

    # Single-process matcher latency, no HTTP: 500 mixed queries, index vs brute force.
    _init(False)
    qs = list(ps["query"][:250]) + list(ns["query"][:250])
    lat: dict[str, list[float]] = {"index_ms": [], "brute_force_ms": []}
    for q in qs:
        n = normalise(q)
        t0 = time.perf_counter()
        _M.best_by_entity(n, limit=TOP)
        lat["index_ms"].append((time.perf_counter() - t0) * 1000)
        t0 = time.perf_counter()
        _M.best_by_entity(n, limit=TOP, brute_force=True)
        lat["brute_force_ms"].append((time.perf_counter() - t0) * 1000)
    summary["matcher_latency_single_thread"] = {
        k: {"p50": pct(v, 50), "p95": pct(v, 95), "p99": pct(v, 99), "mean": round(statistics.fmean(v), 3)}
        for k, v in lat.items()}
    summary["matcher_latency_single_thread"]["queries"] = len(qs)

    n_fulton = int((neg.source == "fulton_vendors").sum())
    fr = summary["test"]["negatives"]["fulton_vendors"]
    summary["workload"] = {
        "fulton_vendor_names_total": n_fulton,
        "expected_reviews_if_all_fulton_vendors_screened": round(fr["false_review_rate"] * n_fulton),
        "expected_blocks_if_all_fulton_vendors_screened": round(fr["false_block_rate"] * n_fulton),
    }
    summary["thresholds"] = th
    summary["list_version"] = sl.version
    summary["seed"] = SEED
    summary["runtime_seconds"] = round(time.time() - t_start, 1)

    keep = ["ent_num", "sdn_type", "split", "damage", "original", "query", "norm", "top_score", "top_ent",
            "top_rule", "top_name", "src_score", "src_rule", "exact_src"]
    pos[keep].to_csv(REPORTS / "positives_scored.csv.gz", index=False)
    neg[["source", "split", "query", "norm", "top_score", "top_ent", "top_rule", "top_name", "exact_hit"]].to_csv(
        REPORTS / "negatives_scored.csv.gz", index=False)
    test_neg.sort_values("top_score", ascending=False).head(25)[
        ["source", "query", "top_score", "top_rule", "top_name"]].to_csv(REPORTS / "top_false_alerts_test.csv", index=False)
    (REPORTS / "metrics.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: summary[k] for k in ("thresholds", "ablation_phonetic_on", "alias_without_alt_csv", "rules_on_caught_test_positives",
                                              "index_vs_brute_force", "matcher_latency_single_thread", "workload")}, indent=2))
    print(json.dumps(summary["test"], indent=2))


if __name__ == "__main__":
    main()
