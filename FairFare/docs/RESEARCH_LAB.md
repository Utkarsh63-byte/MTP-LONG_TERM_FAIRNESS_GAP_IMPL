# Research lab: what limits FairFare, and what fixes it

Experiments only: nothing here changes the app yet. Code in `backend/fairfare/lab/`
(simulator `env.py`, scores and movers `policies.py`, learners `learners.py`,
rider-side learned value `riders.py`, grids `experiments.py`, tables `report.py` /
`summary.py`, training-week validation `validate.py`), raw rows in
`data/lab/*.jsonl`.

**Protocol (every run):** the city's test week, 3 seeds (seed 0 = the offline
Results week, seeds 1-2 re-sample its requests), the leak-free setup (decisions
on travel tables built before the test week, outcomes on tables of every trip),
anything learned is trained on the training week and a seasonal-naive forecast
week only. The lab simulator with no waiting and no repositioning reproduces the
research replay array for array (tested). "P0" = a request lives one 5-minute
slot (the thesis protocol); "P3" = it may wait up to 15 minutes.

## 1. The diagnosis (E1)

Why FairFare (ours) loses riders, per servable request:

| | Served | Lost: no free driver in reach | Lost: a driver was in reach, the rule declined |
|---|---|---|---|
| New York | 65.2 % | 0.5 % | 34.3 % |
| Chicago | 39.2 % | 1.3 % | 59.5 % |
| Bengaluru | 51.7 % | 18.4 % | 29.9 % |

The same FairFare scores **without the learned future-value term** serve
75.0 / 63.5 / 60.6 % with more value in every city. The learned value table is
the main cause: MOMAQL updates it only when a driver gets a trip, never while a
driver waits, so it overrates staying where you are, and the rule then declines
rides (score <= 0). Nothing in the objective counts a lost rider.

## 2. Fixes tried on the dispatcher (E2b, E7)

| Change | Result |
|---|---|
| Requests may wait 15 min | +4.5 to +8 points served for every rule (cheap, realistic) |
| Down-weight the learned future term | the less weight, the more served and more value |
| Retrain the table to also learn the value of waiting (an update for every idle slot) | +7 to +16 points served, more value: fixes part of the decline problem |
| **Rider term in the score**: + U x beta x (1 + kappa x waited / patience) | the big fix: 97-99 % served in New York and Chicago, 77-78 % in Bengaluru |
| Rider term inside the TD reward (retrained) | **harmful** (serves less): it inflates every state value and cancels out |
| Optimal matching (Hungarian) instead of greedy | small, consistent gain (+0.5 points, -0.1 min wait) |

U = the typical trip value (training week); beta = 0.5, kappa = 1. beta was
checked on two training-week samples only (`validate.py`): service rises up to
beta 0.25-0.5 and then flattens, value falls slowly, and in Bengaluru the PT/FT
ratio drifts up for beta >= 1. 0.5 is the knee.

Two dispatchers came out on top:
* **A**: the value table retrained to learn waiting + rider term + optimal matching.
* **B**: no learned future term + rider term + optimal matching (no training at all).

## 3. Key results (mean of 3 seeds)

### Thesis protocol (P0), current FairFare vs B

| | Served % | Value | PT/FT value/h | Between-group var | Busy-share var | Idle h/driver |
|---|---|---|---|---|---|---|
| New York, current | 65.2 | 39,525 | 0.98 | 0.0064 | 0.0074 | 20.9 |
| New York, **B** | **95.6** | **44,239 (+11.9 %)** | 0.97 | 0.0186 | 0.0094 | **18.3** |
| Chicago, current | 39.2 | 82,866 | 1.00 | 0.0087 | 0.0069 | 33.3 |
| Chicago, **B** | **96.6** | **101,161 (+22.1 %)** | 1.00 | 0.0025 | 0.0047 | **27.0** |
| Bengaluru, current | 51.7 | 268,354 | 1.03 | 0.52 | 0.0104 | 28.5 |
| Bengaluru, **B** | **74.4** | **313,429 (+16.8 %)** | 1.04 | 0.80 | 0.0081 | **26.3** |

All on 3 of 3 seeds for served, value and idle. For comparison, Nearest driver
serves 97.8 / 97.1 / 76.8 % but its PT/FT is 1.08 / 2.01 / 0.67 and its
busy-share variance is 2 to 4 times B's; the old rule (Kang et al.) serves
67.0 / 40.6 / 54.2 % at PT/FT 1.72 / 2.45 / 1.35.

### With 15-minute patience (P3)

| Configuration | New York served / value / PT-FT | Chicago | Bengaluru |
|---|---|---|---|
| Current FairFare | 73.3 % / 41,003 / 0.97 | 44.2 % / 87,097 / 1.00 | 56.2 % / 285,943 / 1.02 |
| A | 99.2 % / 42,224 / 0.97 | 97.7 % / 99,747 / 1.01 | 77.0 % / 323,082 / 1.05 |
| **B** | **99.1 % / 44,062 / 0.96** | **97.9 % / 102,398 / 1.02** | **78.2 % / 325,745 / 1.04** |
| B + zone prices | 99.3 % / 44,022 / 0.97 | 97.8 % / 102,362 / 1.02 | 78.7 % / 327,392 / 1.05 |
| B + DQN repositioning | 99.1 % / 44,750 (net 43,079) | 98.2 % / 106,875 (net 103,511) | 78.0 % / 325,088 (net 316,680) |

## 4. Fewer drivers (E4)

| Drivers | New York, current / B | Chicago, current / B | Bengaluru, current / B |
|---|---|---|---|
| 200 | 73.3 / 99.1 % | 44.2 / 97.9 % | 56.2 / 78.2 % |
| 150 | 64.7 / 97.2 % | 38.5 / 95.8 % | 46.2 / 72.5 % |
| 120 | 54.9 / 91.6 % | 31.9 / 91.7 % | 40.0 / 67.9 % |

(P3, served %.) B with 120 drivers serves more riders than the current rule with
200. The fleet size was never the main problem; the declines were. Only in
Bengaluru does "no free driver in reach" grow with fewer drivers (16 -> 22 %).

## 5. Rider fairness across zones (E3)

Zone prices (online primal-dual, a price per zone that rises when its riders
are served below the city rate) add 0.2 to 0.9 points of service and almost
nothing else once the rider term is in: service is already nearly equal across
zones in New York and Chicago. In Bengaluru the gap between zones comes from
"no driver in reach", which prices cannot fix. Not worth adding.

## 6. Repositioning, once dispatch is fixed (E5, E6)

| With B, 200 drivers | New York net value | Chicago net value | Bengaluru net value |
|---|---|---|---|
| No repositioning | 44,062 | 102,398 | 325,745 |
| Highest-demand heuristic | 19,162 | 72,410 | 66,058 |
| Price-based mover | 37,427 | 88,063 | 318,020 |
| Tabular Q (retrained with B) | 42,909 | 101,287 | 312,547 |
| **Double DQN** (retrained with B) | 43,079 | **103,511 (+1.1 %, 3/3)** | 316,680 |

Double DQN beats tabular Q on net value in all three cities, and it is the only
mover with a positive net effect anywhere (Chicago; also +3.3 % at 150 drivers).
Elsewhere repositioning costs slightly more than it adds. Once riders count in
dispatch, there is little left for repositioning to fix.

## 7. Refusals: is a rider in reach always picked? (E8, E9)

A rider is *refused* in a round when they are left waiting although a free
driver the dispatcher could have given them stays free that round (the rule
chose not to match them). Counted per servable rider; "lost after a refusal" =
refused at least once and never served.

| P3 (15 min) | New York refused / lost after refusal | Chicago | Bengaluru |
|---|---|---|---|
| Current FairFare | 38.0 / 26.4 % | 66.4 / 54.6 % | 33.5 / 27.1 % |
| B | 3.5 / 0.4 % | 1.1 / 0.4 % | 6.5 / 3.8 % |
| **B + no-refusal floor** | **0 / 0** | **0 / 0** | **0 / 0** |

In the thesis protocol (P0) the current rule loses 34.2 / 59.4 / 29.3 % of riders
to refusals and B 2.9 / 0.7 / 5.2 %.

**No-refusal floor:** every feasible pair scores at least a tiny positive amount,
so the optimal matching never leaves a rider and a free driver who can reach
each other both unmatched (guaranteed by construction, and measured: 0 in every
run). A contested driver can still go to another rider; those riders are counted
as "lost to competition" (0.5 / 0.6 / 2.6 %).

| P3 | Served | Value | PT/FT | Between-group var | Busy-share var |
|---|---|---|---|---|---|
| New York, B | 99.1 % | 44,062 | 0.96 | 0.022 | 0.0100 |
| New York, B + floor | 99.4 % | 42,803 (-2.9 %) | 0.96 | 0.021 | 0.0111 |
| Chicago, B | 97.9 % | 102,398 | 1.015 | 0.007 | 0.0048 |
| Chicago, B + floor | 98.0 % | 103,113 (+0.7 %) | 1.045 | 0.049 | 0.0054 |
| Bengaluru, B | 78.2 % | 325,745 | 1.04 | 1.3 | 0.0099 |
| Bengaluru, B + floor | 80.6 % | 357,655 (+9.8 %) | 1.14 | 38.7 | 0.0179 |

The trips B refused were the ones whose pay-fairness penalty outweighed the
rider term, so serving them costs pay fairness, mostly in Bengaluru (the old
rule of Kang et al. is at PT/FT 1.35 and between-group variance 153 there, P0).
Forcing the most riders per round instead ("B hard", beta -> infinity) or only at
the rider's last chance gives the same picture (Bengaluru PT/FT 1.13 and 1.11).
The floor alone on the current rule also ends the refusals, but with the learned
future term it loses value in New York (-31 %) and multiplies the busy-share
variance by 3 to 5: B + floor is the better base.

## 8. A rider-side RL agent: the learned value of a waiting rider (E9)

`lab/riders.py`. Every waiting request is an agent (as in Ke, Xiao, Yang and Ye,
"Learning to delay in ride-sourcing systems", IEEE TKDE, arXiv:1902.06228). TD(0)
on the training weeks learns W[time profile, pickup zone, minutes waited], the
chance that a rider left waiting this round is still served later (target 1 if
served next round, 0 if lost, else W of the next state). The dispatcher (B's
scores without the fixed rider term, optimal matching, no-refusal floor) adds
lam x (1 - W) to the rider's pairs: a contested driver goes to the rider most
likely to be lost without them. lam = U (one typical trip), also 0.5 U and 2 U.

| P3, vs B + floor | Served | Value | Wait |
|---|---|---|---|
| New York, R (lam = U) | -0.1 points | -6.3 % | +0.4 min |
| Chicago, R | -0.1 points | -2.5 % | +0.2 min |
| Bengaluru, R | +0.2 points | +0.5 % | +0.05 min |

**Not better** (the same for lam = 0.5 U and 2 U). Once no rider is refused, the
order in which competing riders are served hardly matters: almost every rider
still lost never had a free driver in reach.

## 9. Where the last riders are lost, and a wider pickup reach (E10)

With B + floor in Bengaluru (seed 0), 440 of 2,657 riders (16.6 %) never had a
free driver within the 7 km pickup limit. Their nearest free driver was a median
10.2 km away (34 % within 8.8 km, 53 % within 10.5 km, 70 % within 14 km). Eight
outer zones hold 46 % of them (one zone lost 48 of its 70 riders), and more than
half wait between 18:00 and 02:00. Chicago has 107 such riders (1.4 %), New York
almost none.

A probe with fixed schedules (no learning): the pickup limit grows for riders who
have already waited, in the dispatcher's view and the outcome alike.

| B + floor, P3 | New York served | Chicago served | Bengaluru served / quiet-zone service / wait / PT-FT |
|---|---|---|---|
| Fixed 7-8 km limit | 99.4 % | 98.0 % | 80.6 % / 0.74 / 15.6 min / 1.14 |
| x1.5 at the last chance | 99.6 % | 98.6 % | 86.6 % / 0.80 / 18.3 min / 1.21 |
| x1.25 after 5 min, x1.5 after 10 min | 99.7 % | 98.7 % | 87.4 % / 0.81 / 18.0 min / 1.23 |
| x1.5 after 5 min, x2 after 10 min | 99.8 % | 99.1 % | 89.4 % / 0.86 / 19.6 min / 1.24 |

The reach is the lever that is left for riders: +6 to +9 points in Bengaluru and
fairer service across zones (zone SD 0.16 -> 0.11-0.12), paid for with longer
pickups (mean 15.0 -> 16.3-18.0 min, p90 25 -> 28-33 min) and pay fairness
(PT/FT 1.21-1.24; between-group variance 158-175, as high as the old rule's 153).
Outer-zone evening trips are long and go to whoever is online. The schedules
above are hand-set; learning the reach per zone, hour and wait is the open
rider-side RL question.

## 10. Honest limits

* Three seeds of one test week; Bengaluru is synthetic; the lab is the research
  slot simulator (the live engine's continuous time is not tested here).
* Wait = slots waited in the queue + travel to the pickup.
* B raises the between-group variance a little in New York and Bengaluru
  (still about 200 times below the old rule's); PT/FT stays 0.96-1.04.
* beta is a platform choice (how much a served rider is worth); it was set on
  training data, not tuned on the test week. DQN had no hyperparameter search.
* The no-refusal floor and the wider reach both cost pay fairness in Bengaluru
  (sections 7 and 9); they are trade-offs to choose, not free gains.
* The simulator has no cancellation after a match and no driver declines: a rider
  matched to a 30-minute pickup waits for it, and a driver accepts every pickup.
  The wider-reach probe (E10) leans on that most.
