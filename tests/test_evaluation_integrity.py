"""Checks on the saved evaluation outputs: no leakage across the split, thresholds really come
from the train half, and the headline numbers can be recomputed from the saved rows."""
import json

import pandas as pd
import pytest

from screening.evaluate import RAW, REPORTS, choose_thresholds, half, positive_queries, rate_at, recall_at
from screening.lists import load_sdn


@pytest.fixture(scope="module")
def pos():
    return pd.read_csv(REPORTS / "positives_scored.csv.gz", keep_default_na=False)


@pytest.fixture(scope="module")
def neg():
    return pd.read_csv(REPORTS / "negatives_scored.csv.gz", keep_default_na=False)


@pytest.fixture(scope="module")
def metrics():
    return json.loads((REPORTS / "metrics.json").read_text(encoding="utf-8"))


def test_all_queries_of_an_entity_are_on_one_side(pos):
    assert pos.groupby("ent_num")["split"].nunique().max() == 1
    assert (pos["ent_num"].astype(str).map(half) == pos["split"]).all()


def test_negative_names_split_by_name(neg):
    assert neg.groupby("norm")["split"].nunique().max() == 1
    assert (neg["norm"].map(half) == neg["split"]).all()


def test_thresholds_come_from_train_half_only(pos, neg):
    saved = json.loads((REPORTS / "thresholds.json").read_text(encoding="utf-8"))
    again = choose_thresholds(pos[pos.split == "train"], neg[neg.split == "train"])
    assert (again["review"], again["block"]) == (saved["review"], saved["block"])
    # Changing every test row must not change the thresholds.
    tampered = neg.copy()
    tampered.loc[tampered.split == "test", "top_score"] = 100.0
    again2 = choose_thresholds(pos[pos.split == "train"], tampered[tampered.split == "train"])
    assert (again2["review"], again2["block"]) == (saved["review"], saved["block"])


def test_headline_numbers_recompute(pos, neg, metrics):
    th = metrics["thresholds"]
    tp, tn = pos[pos.split == "test"], neg[neg.split == "test"]
    assert round(recall_at(tp, th["review"]), 4) == metrics["test"]["positives"]["all"]["recall_review_or_block"]
    assert round(recall_at(tp, th["block"]), 4) == metrics["test"]["positives"]["all"]["recall_block"]
    assert round(rate_at(tn, th["review"]), 4) == metrics["test"]["negatives"]["all"]["false_alert_rate"]
    assert round(rate_at(tn, th["block"]), 4) == metrics["test"]["negatives"]["all"]["false_block_rate"]


def test_queries_are_reproducible_from_the_saved_list(pos, metrics):
    sl = load_sdn(RAW)
    assert sl.version["list_id"] == metrics["list_version"]["list_id"]
    again = positive_queries(sl)
    assert again["query"].tolist() == pos["query"].astype(str).tolist()
