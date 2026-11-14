// Mock-mode dispatch rules. They imitate the shape of the real rules (value
// minus a pay-fairness penalty minus an access penalty plus future value) so
// the Decision screens have honest-looking numbers, but they are simple
// formulas, not the trained policies. score = value - pay - access + future.

export const ALGORITHMS = [
  { id: 'nearest', name: 'Nearest driver', family: 'apps', short: 'Sends the closest free driver. How most ride apps started.', gaps: [], model: null },
  { id: 'greedy_eff', name: 'Greedy, value only', family: 'apps', short: 'Takes the pairings worth the most right now, one by one. No fairness at all.', gaps: [], model: null },
  { id: 'hungarian', name: 'Batch optimal matching', family: 'apps', short: 'Solves the best total matching for each batch of requests (Hungarian method).', gaps: [], model: null },
  { id: 'greedy', name: "Greedy with the paper's fairness", family: 'paper', short: "Value minus a penalty for making weekly totals unequal (the paper's Greedy baseline).", gaps: [], model: null },
  { id: 'reassign', name: 'REASSIGN (Lesmana et al. 2019)', family: 'paper', short: 'Best matching first, then moves trips to poorer drivers within a 15% value budget.', gaps: [], model: null },
  { id: 'laf', name: 'LAF (Shi et al. 2021)', family: 'paper', short: 'Adds a fairness penalty to every pairing, then solves the matching optimally.', gaps: [], model: null },
  { id: 'brp', name: 'Balance Ride-Pooling (Raman et al. 2021)', family: 'paper', short: 'Learned value table with fairness on weekly totals, but no view of future demand.', gaps: [], model: 'brp' },
  { id: 'kang', name: 'Old rule: Kang et al. 2024 (equal weekly totals)', family: 'paper', short: 'Learned values plus forecast demand; fair means equal weekly totals.', gaps: [], model: 'kang' },
  { id: 'ours', name: 'FairFare (hours-aware fairness)', family: 'yours', short: 'Fair means equal value per hour (trip worth minus the empty drive), within and between groups, plus a fair share of work; trip worth knows traffic.', gaps: ['1a', '1b', '2'], model: 'ours' },
  { id: 'ours_hungarian', name: 'FairFare + optimal matching', family: 'new', short: "FairFare's scores, solved as one optimal matching per batch.", gaps: ['1a', '1b', '2'], model: 'ours' },
  { id: 'nash_hours', name: 'Hours-weighted Nash welfare', family: 'new', short: 'Maximises the hours-weighted sum of log value per hour: drivers with the least value per hour gain the most.', gaps: ['1b'], model: null },
  { id: 'maxmin_rate', name: 'Max-min value per hour', family: 'new', short: 'Among near-best drivers (within 25% of the best value) picks the lowest value per hour.', gaps: ['1b'], model: null },
];
export const ALGO_BY_ID = Object.fromEntries(ALGORITHMS.map((a) => [a.id, a]));

// Long-run behaviour of each rule in the demo city (used for the warm start,
// the week replays on Compare and the Results table). idle = drivers with no trip all week.
// ratio = value per hour PT / FT (what the rules balance); pay = take-home pay per hour PT / FT.
export const PROFILE = {
  nearest: { ratio: 1.31, pay: 1.22, value: 0.931, within: 1.18, gini: 0.19, util: 0.031, idle: 4, service: 0.93 },
  greedy_eff: { ratio: 1.27, pay: 1.2, value: 1.0, within: 1.15, gini: 0.18, util: 0.029, idle: 5, service: 0.95 },
  hungarian: { ratio: 1.29, pay: 1.21, value: 1.012, within: 1.16, gini: 0.18, util: 0.028, idle: 5, service: 0.96 },
  greedy: { ratio: 1.42, pay: 1.3, value: 0.985, within: 0.96, gini: 0.16, util: 0.027, idle: 2, service: 0.95 },
  reassign: { ratio: 1.36, pay: 1.26, value: 0.991, within: 1.0, gini: 0.16, util: 0.027, idle: 3, service: 0.95 },
  laf: { ratio: 1.47, pay: 1.33, value: 0.994, within: 0.92, gini: 0.15, util: 0.026, idle: 2, service: 0.95 },
  brp: { ratio: 1.49, pay: 1.34, value: 0.979, within: 0.9, gini: 0.15, util: 0.026, idle: 3, service: 0.94 },
  kang: { ratio: 1.54, pay: 1.31, value: 1.006, within: 0.88, gini: 0.15, util: 0.025, idle: 3, service: 0.96 },
  ours: { ratio: 0.97, pay: 1.03, value: 0.984, within: 0.62, gini: 0.09, util: 0.012, idle: 1, service: 0.95 },
  ours_hungarian: { ratio: 0.99, pay: 1.04, value: 0.992, within: 0.64, gini: 0.09, util: 0.012, idle: 1, service: 0.96 },
  nash_hours: { ratio: 1.03, pay: 1.06, value: 0.962, within: 0.7, gini: 0.1, util: 0.015, idle: 1, service: 0.94 },
  maxmin_rate: { ratio: 1.01, pay: 1.05, value: 0.948, within: 0.58, gini: 0.08, util: 0.016, idle: 0, service: 0.93 },
};

const RULES = {
  nearest: { kind: 'nearest' },
  greedy_eff: { kind: 'value' },
  hungarian: { kind: 'value' },
  greedy: { kind: 'total', k: 1.0 },
  reassign: { kind: 'total', k: 0.6 },
  laf: { kind: 'total', k: 0.8, future: true },
  brp: { kind: 'total', k: 1.0 },
  kang: { kind: 'total', k: 1.2, future: true },
  ours: { kind: 'rate', k: 1.0, kb: 1.0, access: 1.0, future: true },
  ours_hungarian: { kind: 'rate', k: 1.0, kb: 1.0, access: 1.0, future: true },
  nash_hours: { kind: 'nash' },
  maxmin_rate: { kind: 'maxmin' },
};

export const ruleKind = (id) => (RULES[id] ?? RULES.ours).kind;

// how the server names a rule inside a sentence (SHORT_ALGO in engine/live.py)
const SHORT = {
  ours: 'FairFare', kang: 'The old rule', nearest: 'The nearest-driver rule',
  greedy_eff: 'The value-only greedy rule', hungarian: 'Batch optimal matching',
  greedy: "The paper's greedy rule", brp: 'Balance Ride-Pooling',
  ours_hungarian: 'FairFare with optimal matching', nash_hours: 'The Nash-welfare rule',
  maxmin_rate: 'The max-min rule',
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
      case 'nash': {
        const kappa = 0.1 * fleet.rate;
        const gain = fleet.rate * h * Math.log(1 + uq / (Math.max(d.cum, 0) + kappa * h));
        pay = u - gain;
        break;
      }
      case 'maxmin':
        pay = uq * clamp((rate - fleet.rate) / Math.max(fleet.rate, 1), -0.5, 0.9) * 0.8;
        break;
      default:
        break;
    }
    const score = value - pay - access + future;
    return { driver_id: d.id, value, pay_penalty: pay, access_penalty: access, future, score, rate, earn: u };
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
