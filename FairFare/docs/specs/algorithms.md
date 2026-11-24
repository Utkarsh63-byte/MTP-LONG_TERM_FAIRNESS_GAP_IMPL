# Spec: new allocation rules + Learn content (agent: algorithms)

> Updated in user test 4: `ours_riders` (FairFare + riders) is added, the app's ten
> rules are listed in docs/CONTRACTS.md section 4 (`nash_hours` below was removed
> after user test 3).
> Updated in user test 3: the app keeps ten rules. `hungarian` ("Batch optimal
> matching") and `maxmin_rate` ("Max-min value per hour") were removed everywhere;
> the optimal-matching helper they shared stays (`new_policies._optimal_matching`,
> used by `ours_hungarian` and `nash_hours`, tested against scipy).

Read first: `docs/CONTRACTS.md` (sections 0, 3, 4, 7 `Learn`),
`backend/fairfare/algorithms/registry.py` (how rules register, `explain`, `resync`,
`FleetState`), the research methods you build on (read-only):
`../ltf/methods/base.py` (VarianceTracker, calibrate_omegas), `../ltf/methods/greedy.py`,
`../ltf/methods/classical.py` (`_hungarian`, REASSIGN, LAF), `../ltf/methods/momaql.py`,
`../ltf/sim/env.py` (SlotContext, Environment), `../ltf/metrics/fairness.py`.
Tests use the tiny city fixtures in `backend/tests/conftest.py`
(`fairfare.sim.adapter.load_runtime("tiny", bundle_path=..., models_dir=..., personas=False)`).

You own only: `backend/fairfare/algorithms/new_policies.py`,
`backend/fairfare/algorithms/learn.py`, `backend/tests/test_new_policies.py`,
`backend/tests/test_learn.py`. Do not edit other files (if registry.py needs a
change, describe it in your report instead), do not run git, do not pip install.
Import research code, never copy it.

## 1. New rules (`new_policies.py`)

Each class: `reset(scenario)`, `assign(ctx) -> (a,2) int64`, `sync(state)` and
`explain_candidates(ctx, row) -> list[dict]` with the registry keys
(`driver_col, driver_id, value, pay_penalty, pay_within, pay_between,
access_penalty, future, score, occupancy_slots, group`, best first, and
`score == value - pay_penalty - access_penalty + future` within 1e-9; add
`"score_label"` and any extra keys you like, e.g. `rate_so_far`, `hours_so_far`).
Register each with `registry.register(algo_id, factory)` at import time;
factories take `(cfg, scenario, models_dir=None, allow_untrained=False)`.
All must run inside `ltf.sim.env.Environment(scenario).run(policy)` and only
ever propose feasible pairs, at most one per request and per driver.

* `nearest`: requests in arrival order (row order); each takes the free feasible
  driver with the smallest pickup distance `scenario.graph.dist[drv_node, req_o]`
  (store the graph at reset); ties by higher utility. Assigns even when utility is
  low (that is what "nearest" does). Explain: score = -pickup_km.
* `ours_hungarian`: FairFare's learned scores solved as one optimal matching
  (the DiDi KDD 2018 idea: learned values + KM matching). Build with
  `registry.new_momaql("ours", cfg, K)` + `registry.load_value_table(agent, "ours",
  models_dir, allow_untrained)`, subclass or wrap MOMAQL so `explain`/`resync`
  keep working (an `isinstance(policy, MOMAQL)` subclass is simplest). Score
  matrix from `_score` over all feasible pairs at the start of the batch, Hungarian
  on it, keep pairs with score > 0, then update the trackers for the chosen pairs
  exactly as `MOMAQL.assign` does.
* `nash_hours`: hours-weighted Nash welfare on pay per hour so far,
  `W = sum_j h_j * log(o_j / h_j + kappa)`, so the marginal gain of giving driver j
  utility u is `h_j * log(1 + u / (o_j + kappa * h_j))`, with `o_j = ctx.cum_utility`,
  `h_j = max(ctx.online_so_far * slot_hours, 0.5)` and `kappa` = 10% of the fleet's
  mean rate so far (`sum o / sum h` over drivers online so far; if no earnings yet,
  the mean positive utility in the batch per hour). Hungarian on the gains
  (positive utility only). Teaching point to state in docstrings and in Learn:
  without the `h_j` weights, Nash welfare on rates equals Nash welfare on totals
  (`sum log(o/H) = sum log o - const`), so the hours weights are what make it
  hours-aware.

* `ours_riders` (user test 4, Gap 3; the app's default rule): FairFare + riders,
  the research lab's rule B with the no-refusal floor (docs/RESEARCH_LAB.md).
  A MOMAQL subclass built from `registry.new_momaql("ours", ...)` so `resync` keeps
  working, with its own `_score`, `assign` and `explain_candidates`:
  `score = u - pay penalty - access penalty + U * beta * (1 + kappa * w)` (FairFare's
  `_penalty`, **no learned future value**, `beta = RIDER_BETA = 0.5`, `kappa =
  RIDER_KAPPA = 1`, `w = wait_fraction(ctx)`: `ctx.req_wait_frac` from the live
  engine, `req_age / patience` from the lab, else 0); one Hungarian matching on
  `no_refusal_weights(score, U)` (a score above `RIDER_FLOOR * U` is its own
  weight, a lower one a weight in (0, floor], larger for a less negative score), then
  the trackers move as in `MOMAQL.assign`. U comes from `rider_term.json`
  (`rider_reference`: mean positive trip value of `ours` on the training week in the
  dispatcher's view); without it the factory raises FileNotFoundError unless
  `allow_untrained=True` (then U is the first batch's mean positive value).
  `explain_candidates` returns the registry keys plus `rider`, with `future = 0` and
  `score = value - pay_penalty - access_penalty + rider`. Tests: registered as a
  `yours` rule after `ours` with gaps 1a, 1b, 2, 3 and `trained` only with the file;
  rider term = U/2 at w = 0, U at w = 1; explanations equal its own score; on random
  batches with negative values no feasible (rider, driver) pair is left with both
  unmatched (while `ours_hungarian` does leave some); the least negative pair goes
  when every score is below zero; a contested driver goes to the rider who waited
  longer; identical assignments to the lab's B + floor; offline replay equal to the
  lab's `B no-refusal P0` seed 0 in all three cities.
`sync(state)` may be a no-op for rules that read `ctx` directly.

Tests (`tests/test_new_policies.py`): each rule registered and `available` in
`registry.list_algorithms()`; each runs in Environment on the tiny city with
`n_assigned > 0`; every proposed pair feasible, unique rows and columns;
`nearest` picks the closest on a hand-made SlotContext; the optimal-matching helper
equals scipy's best total and is >= greedy_eff's on random batches; `ours_hungarian`
with a zero value table and
the same omegas gets total scalarised score >= sequential MOMAQL on a batch;
`nash_hours` prefers the lower-rate driver for equal utility and reduces to
"maximise utility" when all rates are equal; `explain_candidates` identity holds;
`ours_hungarian` raises
FileNotFoundError without a model unless `allow_untrained=True`.

## 2. Learn content (`learn.py`)

`build_learn() -> dict` in the contract `Learn` shape. **Every number is computed**
by running the real policy classes, never typed.

* `situation`: the thesis's teaching example, Bengaluru, Friday 18:00, currency "₹",
  one request (MG Road -> Koramangala, about 6 km), candidates
  Ramesh (full-time, 40 h online this week, Rs 4,000 earned = Rs 100/h, pickup about 2 km),
  Suresh (part-time, 10 h, Rs 2,000 = Rs 200/h, pickup about 1.2 km),
  Mohan (part-time, 8 h online, Rs 600, idle 6 of the 8 h, pickup about 3.5 km),
  plus a small deterministic background fleet (about 9 drivers, both groups) so
  variances are meaningful. Build a research `SlotContext` by hand (m=1) with a
  toy utility (Rs 20/km, congestion multiplier about 1.3 at 18:00), fleet arrays,
  and a minimal scenario-like object for `reset`; calibrate omegas with
  `ltf.methods.base.calibrate_omegas` on a toy result object; resync policies to
  the toy state with `registry.resync`; then for each rule compute
  `registry.explain(...)` and its actual choice (`assign`).
* `algorithms`: for nearest, greedy_eff, greedy, reassign, laf, brp,
  kang, ours, ours_hungarian, nash_hours: `how` (plain English, 2-4
  sentences, for a student revising), `formula` (plain-text math), `strengths`,
  `weaknesses`, `paper` (citation or "used in practice"), `choice`/`choice_name`,
  `steps` (each `{"title","text","rows"}` with the computed numbers per driver:
  value, penalties, future, score), `verdict` (one computed sentence). Learned rules
  use a zero value table here: say so in their steps ("future value is 0 in this
  toy because the table is untrained").
* `concepts`: utility (paper vs time-aware, Gap 1a), variance and the law of total
  variance (within + between), totals vs pay per hour (the blind spot: equal totals
  with 40 h vs 10 h), utilisation / access fairness (Gap 2), omega scaling, the
  MOMAQL value table and TD learning, greedy vs optimal (Hungarian) matching (which
  rules match optimally), Nash welfare, pay vs value, why the dispatcher must not see
  test-week traffic (leakage).
  Each `{"id","title","text","formula"}`, plain language.
* `td_demo`: a tiny computed TD(0) example with the MOMAQL update
  `V(s) <- V(s) + alpha * (r + gamma^k * V(s') - V(s))` (alpha 0.1, gamma 0.9),
  a few iterations with the numbers.

The verdicts must show the thesis's point when the numbers support it: the old
rule (equal totals) picks the driver with the lower weekly total (Suresh), and
FairFare (pay per hour + access) picks a lower-rate driver (Ramesh or Mohan). If
the computed numbers disagree, report it; do not force it.

Tests (`tests/test_learn.py`): shape keys; every contract algorithm present;
each `choice` is a candidate id; numbers finite; kang's choice differs from ours
in the default situation; deterministic output; JSON-serialisable.

## Done when

`pytest tests/test_new_policies.py tests/test_learn.py` green, whole suite green
(`pytest tests -q -m "not slow"`), and your report lists the choices each rule
makes in the Learn situation.
