// Mock-mode dispatch rules. They imitate the shape of the real rules (value
// minus a pay-fairness penalty minus an access penalty plus future value) so
// the Decision screens have honest-looking numbers, but they are simple
// formulas, not the trained policies. score = value - pay - access + future + rider.

// the same ten rules, names, families and words as backend/fairfare/algorithms/registry.py
const TOTALS = 'equal weekly totals';
const PER_HOUR = 'equal value per hour (within and between groups) and equal busy share';
const GREEDY = 'greedy, best pair first';
const OPTIMAL = 'optimal matching per batch';
export const ALGORITHMS = [
  { id: 'nearest', name: 'Nearest driver', family: 'apps', short: 'Sends the closest free driver. How most ride apps started.', gaps: [], model: null, fair_means: 'nothing (distance only)', matching: 'request by request' },
  { id: 'greedy_eff', name: 'Greedy, value only', family: 'apps', short: 'Takes the pairings worth the most right now, one by one. No fairness at all.', gaps: [], model: null, fair_means: 'nothing (value only)', matching: GREEDY },
  { id: 'greedy', name: "Greedy with the paper's fairness", family: 'paper', short: "Value minus a penalty for making weekly totals unequal (the paper's Greedy baseline).", gaps: [], model: null, fair_means: TOTALS, matching: GREEDY },
  { id: 'reassign', name: 'REASSIGN (Lesmana et al. 2019)', family: 'paper', short: 'Best matching first, then moves trips to poorer drivers within a 15% value budget.', gaps: [], model: null, fair_means: TOTALS, matching: 'optimal matching, then bounded moves' },
  { id: 'laf', name: 'LAF (Shi et al. 2021)', family: 'paper', short: 'Adds a fairness penalty to every pairing, then solves the matching optimally.', gaps: [], model: null, fair_means: TOTALS, matching: 'optimal matching on re-weighted pairs' },
  { id: 'brp', name: 'Balance Ride-Pooling (Raman et al. 2021)', family: 'paper', short: 'Learned value table with fairness on weekly totals, but no view of future demand.', gaps: [], model: 'brp', fair_means: TOTALS, matching: GREEDY },
  { id: 'kang', name: 'Old rule: Kang et al. 2024 (equal weekly totals)', family: 'paper', short: 'Learned values plus forecast demand; fair means equal weekly totals.', gaps: [], model: 'kang', fair_means: TOTALS, matching: GREEDY },
  { id: 'ours', name: 'FairFare (hours-aware fairness)', family: 'yours', short: 'Fair means equal value per hour (trip worth minus the empty drive), within and between groups, plus a fair share of work; trip worth knows traffic.', gaps: ['1a', '1b', '2'], model: 'ours', fair_means: PER_HOUR, matching: GREEDY },
  { id: 'ours_riders', name: 'FairFare + riders (no refusals)', family: 'yours', short: "FairFare's fair scores plus a rider term that grows while a rider waits, solved as one optimal matching. A rider a free driver can reach is never refused.", gaps: ['1a', '1b', '2', '3'], model: null, fair_means: `${PER_HOUR}, and no rider refused`, matching: `${OPTIMAL}, never leaving a rider next to a free driver` },
  { id: 'ours_hungarian', name: 'FairFare + optimal matching', family: 'new', short: "FairFare's scores, solved as one optimal matching per batch.", gaps: ['1a', '1b', '2'], model: 'ours', fair_means: PER_HOUR, matching: OPTIMAL },
];
export const ALGO_BY_ID = Object.fromEntries(ALGORITHMS.map((a) => [a.id, a]));

// Long-run behaviour of each rule in the demo city (used for the warm start,
// the week replays on Compare and the Results table). idle = drivers with no trip all week.
// ratio = value per hour PT / FT (what the rules balance); pay = take-home pay per hour PT / FT.
export const PROFILE = {
  nearest: { ratio: 1.31, pay: 1.22, value: 0.931, within: 1.18, gini: 0.19, util: 0.031, idle: 4, service: 0.93 },
  greedy_eff: { ratio: 1.27, pay: 1.2, value: 1.0, within: 1.15, gini: 0.18, util: 0.029, idle: 5, service: 0.95 },
  greedy: { ratio: 1.42, pay: 1.3, value: 0.985, within: 0.96, gini: 0.16, util: 0.027, idle: 2, service: 0.95 },
  reassign: { ratio: 1.36, pay: 1.26, value: 0.991, within: 1.0, gini: 0.16, util: 0.027, idle: 3, service: 0.95 },
  laf: { ratio: 1.47, pay: 1.33, value: 0.994, within: 0.92, gini: 0.15, util: 0.026, idle: 2, service: 0.95 },
  brp: { ratio: 1.49, pay: 1.34, value: 0.979, within: 0.9, gini: 0.15, util: 0.026, idle: 3, service: 0.94 },
  kang: { ratio: 1.54, pay: 1.31, value: 1.006, within: 0.88, gini: 0.15, util: 0.025, idle: 3, service: 0.96 },
  ours: { ratio: 0.97, pay: 1.03, value: 0.984, within: 0.62, gini: 0.09, util: 0.012, idle: 1, service: 0.95 },
  ours_riders: { ratio: 1.02, pay: 1.06, value: 1.05, within: 0.66, gini: 0.1, util: 0.013, idle: 1, service: 0.98 },
  ours_hungarian: { ratio: 0.99, pay: 1.04, value: 0.992, within: 0.64, gini: 0.09, util: 0.012, idle: 1, service: 0.96 },
};

const RULES = {
  nearest: { kind: 'nearest' },
  greedy_eff: { kind: 'value' },
  greedy: { kind: 'total', k: 1.0 },
  reassign: { kind: 'total', k: 0.6 },
  laf: { kind: 'total', k: 0.8, future: true },
  brp: { kind: 'total', k: 1.0 },
  kang: { kind: 'total', k: 1.2, future: true },
  ours: { kind: 'rate', k: 1.0, kb: 1.0, access: 1.0, future: true },
  ours_riders: { kind: 'rate', k: 1.0, kb: 1.0, access: 1.0, future: false, rider: true },
  ours_hungarian: { kind: 'rate', k: 1.0, kb: 1.0, access: 1.0, future: true },
};

// FairFare + riders' rider term: U x beta x (1 + kappa x share of the wait), as the server
export const RIDER_BETA = 0.5;
export const RIDER_KAPPA = 1.0;
export const noRefusal = (id) => Boolean((RULES[id] ?? RULES.ours).rider);

export const ruleKind = (id) => (RULES[id] ?? RULES.ours).kind;

// how the server names a rule inside a sentence (SHORT_ALGO in engine/live.py)
const SHORT = {
  ours: 'FairFare', kang: 'The old rule', nearest: 'The nearest-driver rule',
  greedy_eff: 'The value-only greedy rule',
  greedy: "The paper's greedy rule", brp: 'Balance Ride-Pooling',
  ours_hungarian: 'FairFare with optimal matching',
  ours_riders: 'FairFare + riders',
};

/** "FairFare", "The old rule", "REASSIGN"; `mid` lowers "The" for the middle of a sentence. */
export function ruleLabel(id, mid = false) {
  const label = SHORT[id] ?? (ALGO_BY_ID[id]?.name ?? id).split(' (')[0];
  return mid && label.startsWith('The ') ? `t${label.slice(1)}` : label;
}

const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
const zoneValue = (w, wMean) => 30 * (w - wMean);

/**
 * Score every candidate driver for one request.
 * req: {tripKm, c}  (c = congestion multiplier now)
 * cands: [{id, group, hours, cum, busy, pickupKm, zoneW}], destW = weight of the drop-off zone
 * fleet: {rate, groupRate: [ft, pt, mid], total, busy, hours, w}
 * req.wait = share of the rider's wait that has passed (0..1), req.tripValue = U
 */
export function scoreCandidates(algoId, req, cands, fleet, farePerKm = 20) {
  const R = RULES[algoId] ?? RULES.ours;
  return cands.map((d) => {
    const u = (farePerKm * req.tripKm) / req.c - farePerKm * d.pickupKm * req.c;
    const uq = Math.max(u, 0);
    const h = Math.max(d.hours, 0.5);
    const rate = d.cum / h;
    let value = u;
    let pay = 0;
    let access = 0;
    let future = R.future ? 0.85 * zoneValue(req.destW, fleet.w) - zoneValue(d.zoneW, fleet.w) : 0;
    switch (R.kind) {
      case 'nearest':
        value = -d.pickupKm;
        future = 0;
        break;
      case 'total':
        pay = R.k * uq * ((d.cum - fleet.total) / Math.max(fleet.total, 1)) * 0.6;
        break;
      case 'rate': {
        const gr = fleet.groupRate[d.group] ?? fleet.rate;
        const dx = uq / h;
        const within = R.k * ((rate - gr) + dx / 2) * dx * (fleet.hours / Math.max(fleet.rate, 1)) * 0.5;
        const between = R.kb * uq * ((gr - fleet.rate) / Math.max(fleet.rate, 1)) * 0.8;
        pay = within + between;
        access = R.access * (d.busy - fleet.busy) * uq * 0.5;
        break;
      }
      default:
        break;
    }
    const rider = R.rider ? (req.tripValue ?? farePerKm * 4) * RIDER_BETA * (1 + RIDER_KAPPA * clamp(req.wait ?? 0, 0, 1)) : 0;
    const score = value - pay - access + future + rider;
    return { driver_id: d.id, value, pay_penalty: pay, access_penalty: access, future, rider, score, rate, earn: u };
  });
}

/** One plain sentence: who was chosen and the main reason versus the runner-up. */
export function explainChoice(algoId, chosen, runnerUp, fmt) {
  const name = ALGO_BY_ID[algoId]?.name ?? algoId;
  // rate = value per hour so far (trip worth minus empty drives, per hour online), not pay
  const who = `${chosen.name} (value ${fmt.rate(chosen.rate)} so far over ${fmt.hours(chosen.hours_week)})`;
  if (!runnerUp) return `${name} sent ${who}, the only free driver in reach.`;
  const kind = ruleKind(algoId);
  const payWhy = kind === 'total'
    ? 'a lower weekly total of value'
    : `a lower value per hour so far (${fmt.rate(chosen.rate)} against ${fmt.rate(runnerUp.rate)})`;
  const reasons = [
    [chosen.value - runnerUp.value, kind === 'nearest' ? 'a shorter pickup' : 'a more valuable trip (shorter empty drive)'],
    [runnerUp.pay_penalty - chosen.pay_penalty, payWhy],
    [runnerUp.access_penalty - chosen.access_penalty, 'less time on trips so far for the hours online'],
    [chosen.future - runnerUp.future, 'a drop-off area that keeps them busy next'],
  ].sort((a, b) => b[0] - a[0]);
  return `${name} sent ${who} instead of ${runnerUp.name}: the main reason is ${reasons[0][1]}.`;
}
