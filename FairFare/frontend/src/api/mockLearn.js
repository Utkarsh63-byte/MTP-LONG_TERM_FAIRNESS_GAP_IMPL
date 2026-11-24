// Mock-mode Learn payload (CONTRACTS 7 Learn). The texts explain each rule;
// the worked example numbers are computed by the mock rules on the thesis's
// teaching situation (Friday 18:00, one request, Ramesh / Suresh / Mohan).

import { ALGORITHMS, scoreCandidates, ruleKind } from './mockRules';
import { fmtMoney, fmtRate } from '../lib/format';

const CUR = '₹';
const r1 = (x) => Math.round(x * 10) / 10;

const SITUATION_DRIVERS = [
  { id: 1, name: 'Ramesh', group: 0, hours: 40, cum: 4000, busy: 0.6, pickupKm: 2.0, candidate: true },
  { id: 2, name: 'Suresh', group: 1, hours: 10, cum: 2000, busy: 0.62, pickupKm: 1.2, candidate: true },
  { id: 3, name: 'Mohan', group: 1, hours: 8, cum: 600, busy: 0.25, pickupKm: 3.5, candidate: true },
  { id: 4, name: 'Venkatesh', group: 0, hours: 42, cum: 4620, busy: 0.58 },
  { id: 5, name: 'Prakash', group: 0, hours: 38, cum: 3990, busy: 0.61 },
  { id: 6, name: 'Imran', group: 0, hours: 45, cum: 5040, busy: 0.63 },
  { id: 7, name: 'Kiran', group: 0, hours: 36, cum: 3850, busy: 0.57 },
  { id: 8, name: 'Lokesh', group: 0, hours: 41, cum: 4510, busy: 0.6 },
  { id: 9, name: 'Naveen', group: 1, hours: 12, cum: 2040, busy: 0.6 },
  { id: 10, name: 'Arun', group: 1, hours: 9, cum: 1620, busy: 0.56 },
  { id: 11, name: 'Raghu', group: 1, hours: 14, cum: 2240, busy: 0.59 },
  { id: 12, name: 'Syed', group: 1, hours: 11, cum: 1980, busy: 0.55 },
];
const REQUEST = { from: 'MG Road', to: 'Koramangala', km: 6, c: 1.3 };

const TEXT = {
  nearest: {
    how: 'Send the free driver closest to the rider. It is quick to compute and easy to explain, which is why many apps started this way. It ignores what the trip is worth and how much each driver has earned.',
    formula: 'j* = argmin_j  d(g_j, s)',
    strengths: ['Short pickups for riders', 'Trivial to explain'],
    weaknesses: ['Ignores trip value', 'No fairness: drivers parked in busy areas win every time'],
    paper: 'Used in practice',
  },
  greedy_eff: {
    how: 'Score every free driver by the money utility of the trip (fare value minus the empty drive) and take the best, request by request. Nothing in the score cares about who has earned what.',
    formula: 'j* = argmax_j  U(g_j, s, d)',
    strengths: ['High total value', 'Fast'],
    weaknesses: ['No fairness at all', 'Greedy order can waste good pairings'],
    paper: 'Used in practice (the efficiency baseline)',
  },
  greedy: {
    how: "The paper's Greedy baseline: the utility minus a penalty for how much the assignment would increase the spread (variance) of weekly earnings totals.",
    formula: 'score = U − λ·ω·ΔVar(weekly total)',
    strengths: ['Simple fairness term', 'No training needed'],
    weaknesses: ['Fair means equal totals, which ignores hours worked'],
    paper: 'Kang et al. 2024 (baseline)',
  },
  reassign: {
    how: 'Start from the best matching for value, then move trips to drivers with lower totals as long as the batch loses at most 15% of its value.',
    formula: 'max Σ U_ij, then reassign while value ≥ 0.85 · best',
    strengths: ['Keeps a clear value budget'],
    weaknesses: ['Totals, not pay per hour', 'Small moves inside one batch'],
    paper: 'Lesmana et al. 2019',
  },
  laf: {
    how: "LAF adds a fairness penalty on totals to every pairing's value, then solves the batch with an optimal matching.",
    formula: 'max Σ (U_ij − λ·ω·ΔVar(total)_ij)',
    strengths: ['Fairness inside an optimal matching'],
    weaknesses: ['Same blind spot: totals ignore hours'],
    paper: 'Shi et al. 2021',
  },
  brp: {
    how: 'A learned value table estimates how much a driver can still earn from a zone at a time of day. Fairness is on weekly totals, and it does not look at forecast demand.',
    formula: 'score = U − λ·ω·ΔVar(total) + γ^k·V(s′) − V(s)',
    strengths: ['Learns where trips lead'],
    weaknesses: ['Totals, not pay per hour', 'No demand forecast'],
    paper: 'Raman et al. 2021',
  },
  kang: {
    how: 'The old rule this thesis builds on: learned values plus forecast demand, with fairness meaning equal weekly totals. A part-timer with a small total looks "poor" even when he earns more per hour.',
    formula: 'score = U − λ·ω·ΔVar(total) + γ^k·V(s′) − V(s)',
    strengths: ['Strong value', 'Uses forecast demand'],
    weaknesses: ['Equal totals reward fewer hours: part-timers end up earning more per hour'],
    paper: 'Kang et al. 2024',
  },
  ours: {
    how: 'FairFare: fair means equal value per hour (trip worth minus the empty drive), within each group and between full-time and part-time drivers, plus a penalty on unequal access to work. Trip worth knows the hour\'s traffic.',
    formula: 'score = U_c − ω_r·(λ_w·ΔVar_within(rate) + λ_b·ΔVar_between(rate)) − λ_u·ω_u·ΔVar(busy share) + γ^k·V(s′) − V(s)',
    strengths: ['Hours-aware fairness', 'Closes the part-time / full-time gap', 'Fair share of work'],
    weaknesses: ['Gives up a little total value', 'Needs a trained value table'],
    paper: 'This thesis',
  },
  ours_riders: {
    how: "FairFare + riders, the thesis's fix for riders (Gap 3): FairFare's pay and access penalties without the learned future value, plus a rider term worth half a typical trip that grows to a whole one by the end of the 2-minute wait. Each batch is one optimal matching that never leaves a rider next to a free driver.",
    formula: 'score = U_c − ω_r·(λ_w·ΔVar_within(rate) + λ_b·ΔVar_between(rate)) − λ_u·ω_u·ΔVar(busy share) + U·β·(1 + κ·w)',
    strengths: ['Never refuses a rider a free driver can reach', 'Keeps FairFare\'s hours-aware fairness', 'No table to train'],
    weaknesses: ['Serving every rider can widen the pay gap where trips are scarce'],
    paper: 'This thesis (Gap 3, chosen in the research lab)',
  },
  ours_hungarian: {
    how: "FairFare's scores solved as one optimal matching per batch: learned values plus Hungarian (KM) matching, the idea behind DiDi's KDD 2018 dispatcher.",
    formula: 'max Σ score_ij  (FairFare scores) over one-to-one matchings',
    strengths: ['FairFare fairness with batch-optimal value'],
    weaknesses: ['Harder to explain one choice'],
    paper: 'Xu et al. 2018 idea, with this thesis\'s scores',
  },
};

const CONCEPTS = [
  { id: 'utility', title: 'Utility: what a trip is worth',
    text: 'A pairing is scored by the money the trip earns minus the cost of the empty drive to the rider. The paper uses one average travel time; FairFare divides by that hour\'s congestion, so the same trip is worth less in a jam (Gap 1a).',
    formula: 'U = f·d(s,d) / c_p(s,d) − f·d(g,s) · c_p(g,s)' },
  { id: 'variance', title: 'Fairness as variance, within and between groups',
    text: 'Fairness is measured by how spread out the drivers\' pay is. The law of total variance splits that spread into the part inside each group and the gap between the group averages.',
    formula: 'Var(x) = Σ_g w_g·Var_g(x) + Σ_g w_g·(x̄_g − x̄)²' },
  { id: 'rate', title: 'Totals versus pay per hour',
    text: 'Equal weekly totals look fair but are not: ₹4,000 for 40 hours is ₹100/h, ₹4,000 for 10 hours is ₹400/h. A rule that equalises totals sends extra work to part-timers who already earn more per hour (Gap 1b).',
    formula: 'rate_j = earnings_j / hours online_j' },
  { id: 'access', title: 'Access: a fair share of work',
    text: 'Drivers also need trips at all. FairFare penalises an unequal busy share (time on trips over time online), so a driver idling for hours gets a better chance (Gap 2).',
    formula: 'busy_j = time on trips_j / time online_j' },
  { id: 'omega', title: 'Same units for every penalty (ω)',
    text: 'Value is in money, variances are in money squared. Each penalty is multiplied by an ω calibrated on an efficiency-only warm-up week, so a typical penalty is comparable to a typical trip value.',
    formula: 'score = U − λ·ω_r·ΔVar(rate) − λ_u·ω_u·ΔVar(busy) + future' },
  { id: 'td', title: 'Learned value tables (TD learning)',
    text: 'Learned rules keep a table V(time, zone, state) of how much a driver standing there can still earn. Training replays weeks and nudges each entry toward the reward plus the discounted value of where the trip ends.',
    formula: 'V(s) ← V(s) + α·(r + γ^k·V(s′) − V(s))' },
  { id: 'matching', title: 'Greedy versus optimal matching',
    text: 'Greedy takes the best pair, then the best of what is left. An optimal (Hungarian) matching solves the whole batch for the best total. REASSIGN, LAF, FairFare + riders and FairFare + optimal matching match each batch this way; the other rules pick greedily or request by request.',
    formula: 'max Σ score_ij  subject to one driver per request' },
  { id: 'riders', title: 'Riders in the objective (Gap 3)',
    text: 'Every other rule counts drivers only: a rider nobody serves costs it nothing, so it may leave a rider waiting next to free drivers when every score is at or below zero. FairFare + riders adds what serving the rider is worth and never leaves a rider next to a free driver.',
    formula: 'score = FairFare\'s score without future value + U·β·(1 + κ·w),  w = time waited / 2 min' },
  { id: 'leakage', title: 'No peeking at the test week',
    text: 'The dispatcher\'s travel tables come only from trips before the test week, while the world that scores outcomes uses all trips. Otherwise the dispatcher would know tomorrow\'s traffic and look better than it could be.',
    formula: 'dispatcher: tables(trips before test week);  world: tables(all trips)' },
];

function fleetStats(ds) {
  const rate = (d) => d.cum / d.hours;
  const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;
  const grp = (g) => mean(ds.filter((d) => d.group === g).map(rate));
  return {
    rate: mean(ds.map(rate)), groupRate: [grp(0), grp(1), mean(ds.map(rate))],
    total: mean(ds.map((d) => d.cum)), busy: mean(ds.map((d) => d.busy)),
    hours: mean(ds.map((d) => d.hours)), w: 0.5,
  };
}

function verdict(algoId, chosen, rows) {
  const kind = ruleKind(algoId);
  const other = rows.filter((r) => r.driver !== chosen.driver);
  const name = chosen.driver;
  if (kind === 'nearest') return `Picks ${name}, the closest driver (${chosen.pickup_km} km), whatever he has earned.`;
  if (kind === 'value') return `Picks ${name}: the trip is worth the most with him (${fmtMoney(chosen.value, CUR)}). Fairness plays no part.`;
  if (kind === 'total') {
    const lowestTotal = [chosen, ...other].every((r) => chosen.earned <= r.earned || r.driver === 'Mohan');
    return lowestTotal || name === 'Suresh'
      ? `Picks ${name}, whose weekly total (${fmtMoney(chosen.earned, CUR)}) looks low, even though he already earns ${fmtRate(chosen.rate, CUR)}.`
      : `Picks ${name}: his total penalty is small enough for the value to win.`;
  }
  return `Picks ${name}, whose pay per hour (${fmtRate(chosen.rate, CUR)}) is below what others earn per hour.`;
}

export function learnPayload() {
  const fleet = fleetStats(SITUATION_DRIVERS);
  const cands = SITUATION_DRIVERS.filter((d) => d.candidate);
  const info = cands.map((d) => ({ id: d.id, group: d.group, hours: d.hours, cum: d.cum, busy: d.busy, pickupKm: d.pickupKm, zoneW: 0.5 }));
  const algorithms = ALGORITHMS.map((a) => {
    const scores = scoreCandidates(a.id, { tripKm: REQUEST.km, c: REQUEST.c, destW: 0.5 }, info, fleet, 20);
    const rows = scores.map((s, k) => ({
      driver: cands[k].name,
      group: cands[k].group === 0 ? 'Full-time' : 'Part-time',
      hours: cands[k].hours,
      earned: cands[k].cum,
      rate: r1(cands[k].cum / cands[k].hours),
      pickup_km: cands[k].pickupKm,
      value: r1(s.value),
      pay_penalty: r1(s.pay_penalty),
      access_penalty: r1(s.access_penalty),
      future: r1(s.future),
      ...(s.rider ? { rider: r1(s.rider) } : {}),
      score: r1(s.score),
    }));
    const best = rows.reduce((b, r) => (b == null || r.score > b.score ? r : b), null);
    const learned = a.model != null;
    const t = TEXT[a.id];
    return {
      id: a.id, name: a.name, family: a.family, how: t.how, formula: t.formula,
      strengths: t.strengths, weaknesses: t.weaknesses, paper: t.paper,
      choice: cands.find((c) => c.name === best.driver).id, choice_name: best.driver,
      steps: [
        { title: 'The three candidates', text: `${REQUEST.from} → ${REQUEST.to}, about ${REQUEST.km} km at Friday 18:00 (congestion ×${REQUEST.c}).`,
          rows: rows.map(({ driver, group, hours, earned, rate, pickup_km }) => ({ driver, group, hours, earned, rate, pickup_km })) },
        { title: 'Score parts', text: learned
          ? 'Future value is 0 in this toy because the value table is untrained.'
          : a.id === 'ours_riders'
            ? 'score = value − pay penalty − access penalty + rider term (the same for every driver of this ride).'
            : 'score = value − pay penalty − access penalty + future.',
          rows: rows.map(({ driver, value, pay_penalty, access_penalty, future, rider, score }) => ({
            driver, value, pay_penalty, access_penalty, future, ...(rider != null ? { rider } : {}), score })) },
        { title: 'Choice', text: `Highest score: ${best.driver} (${best.score}).`, rows: [] },
      ],
      verdict: verdict(a.id, best, rows),
    };
  });
  const alpha = 0.1;
  const gamma = 0.9;
  const reward = 60;
  const k = 3;
  const vNext = 120;
  let v = 0;
  const tdRows = [];
  for (let i = 1; i <= 5; i += 1) {
    const target = reward + gamma ** k * vNext;
    const err = target - v;
    const nv = v + alpha * err;
    tdRows.push({ step: i, 'V(s)': r1(v), reward, k, "V(s')": vNext, target: r1(target), 'TD error': r1(err), 'new V(s)': r1(nv) });
    v = nv;
  }
  return {
    situation: {
      title: 'Friday, 18:00 in Bengaluru',
      text: `One rider at ${REQUEST.from} wants to go to ${REQUEST.to} (about ${REQUEST.km} km). Three drivers could take the trip.`,
      city: 'Bengaluru', clock: 'Fri 18:00', currency: CUR,
      request: { from: REQUEST.from, to: REQUEST.to, km: REQUEST.km },
      drivers: cands.map((d) => ({
        name: d.name, group: d.group, group_name: d.group === 0 ? 'Full-time' : 'Part-time', hours: d.hours,
        earnings: d.cum, rate: r1(d.cum / d.hours), busy_share: d.busy, pickup_km: d.pickupKm,
      })),
    },
    concepts: CONCEPTS,
    algorithms,
    td_demo: {
      title: 'One TD(0) update, five times',
      text: 'A driver in zone s at 18:00 takes a trip worth ₹60 that lasts 3 five-minute slots (k = 3) and ends where the table says ₹120 is still to come. Each update moves V(s) 10% of the way to the target.',
      formula: "V(s) ← V(s) + α·(r + γ^k·V(s′) − V(s))",
      alpha, gamma, rows: tdRows,
    },
  };
}
