import random

import pytest

from screening.lists import load_sdn
from screening.matcher import Matcher, score_pair
from screening.normalise import normalise
from screening.perturb import drop_token, typo, word_order

from conftest import FIX


@pytest.fixture(scope="module")
def m():
    return Matcher(load_sdn(FIX / "sdn_a"))


def top(m, q):
    res = m.best_by_entity(normalise(q), limit=3)
    return res[0] if res else None


def test_list_loads_entities_aliases_addresses():
    sl = load_sdn(FIX / "sdn_a")
    assert len(sl.entities) == 300
    assert any(n.name_type == "aka" for n in sl.names)
    assert sl.entities[306].countries  # add.csv countries attached to BANCO NACIONAL DE CUBA
    assert sl.version["list_id"] and len(sl.version["file_sha256"]) == 3


def test_exact_and_word_order(m):
    assert top(m, "Banco Nacional de Cuba")["ent_num"] == 306
    t = top(m, "Cuba Banco Nacional de")
    assert t["ent_num"] == 306 and t["rule"] == "exact"


def test_individual_given_name_first(m):
    t = top(m, "Ayman Al Zawahiri")
    assert t["ent_num"] == 2676


def test_typo_scores_below_exact(m):
    t = top(m, "Banco Nacionall de Cuba")
    assert t["ent_num"] == 306 and 85 < t["score"] < 100 and t["rule"] == "token_sort"


def test_alias_matches_its_entity(m):
    assert top(m, "National Bank of Cuba")["ent_num"] == 306


def test_short_names_need_exact_match():
    assert score_pair("pkk", "pkkx")[1] == "none"
    assert score_pair("pkk", "pkk") == (100.0, "exact")


def test_subset_rule_needs_coverage():
    # 3 of 8 tokens is not a "dropped token" match
    s, rule = score_pair("research and development",
                         "research and development enterprise almaz institute of physics")
    assert rule == "token_sort"
    s, rule = score_pair("iron mountain", "iron mountain enterprises")
    assert rule == "token_subset" and s == 90.0


def test_index_agrees_with_brute_force_on_fixture(m):
    rng = random.Random(1)
    names = [n.raw for n in m.names if n.name_type == "primary"][:120]
    for raw in names:
        q = normalise(typo(raw, rng) or raw)
        a = m.best_by_entity(q, limit=1)
        b = m.best_by_entity(q, limit=1, brute_force=True)
        assert (a[0]["score"] if a else 0) == pytest.approx(b[0]["score"] if b else 0)


def test_perturbations_are_seeded_and_never_drop_legal_words():
    r1, r2 = random.Random(7), random.Random(7)
    assert typo("ABDUL RAHMAN TRADING", r1) == typo("ABDUL RAHMAN TRADING", r2)
    rng = random.Random(3)
    for _ in range(50):
        out = drop_token("LIMITED LIABILITY COMPANY ALFA BETA GAMMA", rng)
        assert out.startswith("LIMITED LIABILITY COMPANY ALFA")
    assert word_order("JOINT STOCK COMPANY SBERBANK", rng) == "SBERBANK JOINT STOCK COMPANY"
