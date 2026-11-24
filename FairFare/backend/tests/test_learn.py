"""Phase 2 - Learn content (docs/specs/algorithms.md, section 2).

The Learn page's worked example: one request in Bengaluru on Friday at 18:00
and three candidates (Ramesh, Suresh, Mohan). Every number comes from running
the real policy classes on a hand-built research SlotContext.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from fairfare.algorithms import learn as L
from fairfare.algorithms import registry as R

CONTRACT_IDS = ["nearest", "greedy_eff", "greedy", "reassign", "laf", "brp",
                "kang", "ours", "ours_riders", "ours_hungarian"]
ALGO_KEYS = {"id", "name", "family", "how", "formula", "strengths", "weaknesses", "paper",
             "choice", "choice_name", "steps", "verdict"}
CONCEPT_IDS = {"pay_vs_value", "utility", "variance", "totals_vs_rate", "utilisation",
               "omega", "value_table", "matching", "riders", "leakage"}
DROPPED = ("hungarian", "maxmin_rate", "Batch optimal matching", "Max-min", "max-min",
           "nash_hours", "Nash")


@pytest.fixture(scope="module")
def learn():
    return L.build_learn()


def _walk(x, path="learn"):
    if isinstance(x, dict):
        for k, v in x.items():
            assert isinstance(k, str), path
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(x, (list, tuple)):
        for i, v in enumerate(x):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, x


def _by_id(learn):
    return {a["id"]: a for a in learn["algorithms"]}


def _cand(learn):
    return {c["id"]: c for c in learn["situation"]["candidates"]}


# --------------------------------------------------------------------------
# shape
# --------------------------------------------------------------------------
def test_learn_has_the_contract_shape(learn):
    assert set(learn) >= {"situation", "concepts", "algorithms", "td_demo"}
    for c in learn["concepts"]:
        assert {"id", "title", "text", "formula"} <= set(c)
        assert all(isinstance(c[k], str) and c[k] for k in ("id", "title", "text", "formula"))
    assert CONCEPT_IDS <= {c["id"] for c in learn["concepts"]}
    for a in learn["algorithms"]:
        assert ALGO_KEYS <= set(a), a["id"]
        for k in ("how", "formula", "paper", "verdict", "name", "choice_name"):
            assert isinstance(a[k], str) and a[k], (a["id"], k)
        assert isinstance(a["strengths"], list) and a["strengths"]
        assert isinstance(a["weaknesses"], list) and a["weaknesses"]
        assert a["steps"], a["id"]
        for s in a["steps"]:
            assert {"title", "text", "rows"} <= set(s)
            assert isinstance(s["rows"], list)
            assert all(isinstance(r, dict) for r in s["rows"])
    sit = learn["situation"]
    assert sit["currency"] == "₹" and sit["city"] == "Bengaluru"
    assert len(sit["candidates"]) == 3


def test_every_contract_algorithm_is_explained_in_order(learn):
    ids = [a["id"] for a in learn["algorithms"]]
    assert ids == CONTRACT_IDS
    assert ids == [a["id"] for a in R.list_algorithms()]
    for a in learn["algorithms"]:
        spec = R.get_spec(a["id"])
        assert a["name"] == spec.name and a["family"] == spec.family


def test_the_concepts_are_exactly_these_and_the_dropped_rules_never_appear(learn):
    assert {c["id"] for c in learn["concepts"]} == CONCEPT_IDS
    text = json.dumps(learn, ensure_ascii=False)
    for word in DROPPED:
        assert word not in text.replace("ours_hungarian", ""), word


def test_matching_concept_is_computed_and_names_the_rules_that_match(learn):
    m = next(c for c in learn["concepts"] if c["id"] == "matching")
    # the 2 x 2 example: greedy takes the best single pair (₹100) then ₹10; the best total
    # is ₹80 + ₹70
    assert "total ₹110" in m["text"] and "total ₹150" in m["text"]
    for rule in ("LAF", "FairFare + optimal matching"):
        assert rule in m["text"], rule


def test_each_choice_is_a_candidate(learn):
    cands = _cand(learn)
    for a in learn["algorithms"]:
        assert a["choice"] in cands, a["id"]
        assert a["choice_name"] == cands[a["choice"]]["name"]
        chosen = [r for s in a["steps"] for r in s["rows"] if r.get("chosen")]
        assert chosen and all(r["driver_id"] == a["choice"] for r in chosen), a["id"]


def test_numbers_are_finite_and_json_safe(learn):
    n = 0
    for path, v in _walk(learn):
        assert v is None or isinstance(v, (str, bool, int, float)), path
        if isinstance(v, float):
            assert math.isfinite(v), path
            n += 1
    assert n > 100
    json.dumps(learn, allow_nan=False, ensure_ascii=False)


def test_build_learn_is_deterministic(learn):
    again = L.build_learn()
    assert json.dumps(again, sort_keys=True) == json.dumps(learn, sort_keys=True)
    assert again is not learn


# --------------------------------------------------------------------------
# the numbers are the policies' own numbers
# --------------------------------------------------------------------------
def test_situation_numbers_are_computed(learn):
    c = {x["key"]: x for x in learn["situation"]["candidates"]}
    assert c["ramesh"]["rate"] == pytest.approx(100.0)
    assert c["suresh"]["rate"] == pytest.approx(200.0)
    assert c["mohan"]["rate"] == pytest.approx(75.0)
    assert c["mohan"]["idle_hours"] == pytest.approx(6.0)
    assert [c[k]["group"] for k in ("ramesh", "suresh", "mohan")] == [0, 1, 1]
    for k, km in (("ramesh", 2.0), ("suresh", 1.2), ("mohan", 3.5)):
        assert c[k]["pickup_km"] == pytest.approx(km, abs=0.3)
    # the time-aware value is below the paper's when the roads are congested
    for x in c.values():
        assert x["value"] < x["value_paper"]
    fleet = learn["situation"]["fleet"]
    assert fleet["n_drivers"] >= 10
    assert fleet["rate_var"] == pytest.approx(fleet["rate_within"] + fleet["rate_between"])


def test_choices_match_running_the_policies(learn):
    w = L.toy_world()
    for a in learn["algorithms"]:
        pol = R.make_policy(a["id"], w.cfg, w.scenario, allow_untrained=True)
        pol.reset(w.scenario)
        R.resync(pol, w.state)
        pairs = pol.assign(w.ctx)
        assert len(pairs) == 1, a["id"]
        assert int(w.ctx.drv_idx[pairs[0, 1]]) == a["choice"], a["id"]


def test_score_rows_add_up(learn):
    checked = 0
    for a in learn["algorithms"]:
        for s in a["steps"]:
            for r in s["rows"]:
                if {"value", "pay_penalty", "access_penalty", "future", "score"} <= set(r):
                    assert r["score"] == pytest.approx(
                        r["value"] - r["pay_penalty"] - r["access_penalty"] + r["future"]
                        + r.get("rider", 0.0), abs=1e-6), a["id"]
                    assert ("rider" in r) == (a["id"] == "ours_riders"), a["id"]
                    checked += 1
    assert checked >= 3 * len(CONTRACT_IDS)


def test_learned_rules_say_their_table_is_untrained(learn):
    algos = _by_id(learn)
    for i in ("brp", "kang", "ours", "ours_hungarian"):
        text = " ".join(s["text"] for s in algos[i]["steps"]).lower()
        assert "untrained" in text, i
        futures = [r["future"] for s in algos[i]["steps"] for r in s["rows"] if "future" in r]
        assert futures and all(f == 0.0 for f in futures), i


# --------------------------------------------------------------------------
# the teaching point
# --------------------------------------------------------------------------
def test_old_rule_and_fairfare_disagree(learn):
    algos = _by_id(learn)
    assert algos["kang"]["choice"] != algos["ours"]["choice"]


def test_learn_shows_the_thesis_point(learn):
    algos = _by_id(learn)
    c = _cand(learn)
    kang, ours = c[algos["kang"]["choice"]], c[algos["ours"]["choice"]]
    # the old rule (equal totals) picks Suresh, the part-timer with the lower weekly
    # total; FairFare (pay per hour + access) picks a driver with a lower pay per hour
    assert kang["key"] == "suresh"
    assert ours["key"] in ("ramesh", "mohan")
    assert ours["rate"] < kang["rate"]
    assert "Suresh" in algos["kang"]["verdict"]
    assert ours["name"] in algos["ours"]["verdict"]



# --------------------------------------------------------------------------
# TD demo
# --------------------------------------------------------------------------
def test_td_demo_is_the_momaql_update(learn):
    td = learn["td_demo"]
    assert td["alpha"] == pytest.approx(0.1) and td["gamma"] == pytest.approx(0.9)
    its = td["iterations"]
    assert len(its) >= 4
    for it in its:
        assert it["discount"] == pytest.approx(td["gamma"] ** it["k"])
        assert it["target"] == pytest.approx(it["reward"] + it["discount"] * it["v_next"])
        assert it["td_error"] == pytest.approx(it["target"] - it["v_before"])
        assert it["v_after"] == pytest.approx(it["v_before"] + td["alpha"] * it["td_error"])
    # values climb towards the fixed point and stay below it
    for sid, goal in td["fixed_point"].items():
        vals = [it["v_after"] for it in its if it["state"] == sid]
        assert vals == sorted(vals) and vals[-1] < goal + 1e-9
        assert td["final"][sid] == pytest.approx(vals[-1])


# --------------------------------------------------------------------------
# FairFare + riders (Gap 3)
# --------------------------------------------------------------------------
def test_fairfare_riders_steps_show_the_rider_term_it_used(learn):
    a = _by_id(learn)["ours_riders"]
    w = L.toy_world()
    U = L.toy_trip_value(w)
    rows = [r for s in a["steps"] for r in s["rows"] if "rider" in r and "score" in r]
    assert rows and all(r["future"] == 0.0 for r in rows)
    assert all(r["rider"] == pytest.approx(0.5 * U) for r in rows)      # just asked: w = 0
    term = next(s for s in a["steps"] if s["title"] == "The rider term")["rows"]
    assert [round(r["share_of_wait"], 2) for r in term] == [0.0, 0.5, 1.0]
    assert [r["rider"] for r in term] == pytest.approx([0.5 * U, 0.75 * U, U])
    # one ride: the rider term is the same for every driver, so FairFare's choice stands
    assert a["choice"] == _by_id(learn)["ours"]["choice"]
    assert a["learned"] is False and "FairFare + riders" in a["verdict"]


def test_the_riders_concept_is_a_refusal_fairfare_makes_and_fairfare_riders_fixes(learn):
    from fairfare.engine.live import first_name

    w = L.toy_world()
    rx = L._riders_example(w)
    assert rx["ours"]["chosen"] is None                                  # FairFare refuses
    assert all(r["score"] <= 0 for r in rx["ours"]["rows"]) and len(rx["ours"]["rows"]) == 2
    chosen = rx["ours_riders"]["chosen"]
    assert chosen is not None                                            # ... riders serves
    U = L.toy_trip_value(w)
    by = {r["driver_id"]: r for r in rx["ours_riders"]["rows"]}
    old = {r["driver_id"]: r for r in rx["ours"]["rows"]}
    assert by[chosen]["score"] == pytest.approx(old[chosen]["score"] + 0.5 * U)
    c = next(x for x in learn["concepts"] if x["id"] == "riders")
    assert "sends nobody" in c["text"] and first_name(w.names[chosen]) in c["text"]
    assert "Gap 3" in c["title"]
