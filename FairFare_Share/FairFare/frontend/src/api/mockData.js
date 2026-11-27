// Mock-mode "offline results": a synthetic week replay per rule for the
// Compare and Results screens (CONTRACTS 7 Compare / Results / ResultRow).

import { ALGORITHMS, ALGO_BY_ID, PROFILE } from './mockRules';
import { mulberry32, hashString } from './random';
import { MOCK_CITY_META } from './mockCity';

const HOURS = 168;
const BASE = 85; // ₹/h, full-time pay per hour
const WEEK_VALUE = 1_640_000;
const WEEK_SERVED = 13_400;
const DEMAND = [0.35, 0.25, 0.15, 0.1, 0.1, 0.15, 0.35, 0.6, 0.85, 0.8, 0.65, 0.6, 0.65, 0.65, 0.6, 0.65, 0.75, 0.95, 1, 1, 0.95, 0.85, 0.75, 0.55];
const DAY_FACTOR = [0.95, 0.97, 1.0, 1.02, 1.12, 1.08, 0.86];
const round = (x, d = 2) => Math.round(x * 10 ** d) / 10 ** d;

const CUM = (() => {
  const w = Array.from({ length: HOURS }, (_, h) => DEMAND[h % 24] * DAY_FACTOR[Math.floor(h / 24)]);
  const total = w.reduce((a, b) => a + b, 0);
  const out = [0];
  for (let h = 0; h < HOURS; h += 1) out.push(out[h] + w[h] / total);
  return out;
})();

const FLEET = (() => {
  const r = mulberry32(2024);
  const out = [];
  for (let i = 0; i < 60; i += 1) {
    const g = i < 24 ? 0 : i < 51 ? 1 : 2;
    const shifts = [];
    if (g === 0) {
      const off = r.int(0, 7);
      for (let d = 0; d < 7; d += 1) if (d !== off) { const s = 7 + r.uniform(0, 3); shifts.push([d * 24 + s, d * 24 + s + 9 + r.uniform(0, 2)]); }
    } else if (g === 1) {
      const days = r.shuffle([0, 1, 2, 3, 4, 5, 6]).slice(0, r.int(3, 6));
      for (const d of days) { const s = d >= 5 ? 12 + r.uniform(0, 6) : 17 + r.uniform(0, 2.5); shifts.push([d * 24 + s, d * 24 + s + 3 + r.uniform(0, 1)]); }
    } else {
      const days = r.shuffle([0, 1, 2, 3, 4, 5, 6]).slice(0, r.int(4, 6));
      for (const d of days) { const s = 11 + r.uniform(0, 4); shifts.push([d * 24 + s, d * 24 + s + 5 + r.uniform(0, 2)]); }
    }
    out.push({ g, shifts, noise: r.normal(0, 0.1) });
  }
  return out;
})();

const hoursAt = (d, h) => d.shifts.reduce((s, [a, b]) => s + Math.max(0, Math.min(b, h) - a), 0);

function ratioAt(algo, h) {
  if (h < 3) return null;
  const p = PROFILE[algo];
  const ph = (hashString(algo) % 628) / 100;
  return p.ratio + (1.12 - p.ratio) * Math.exp(-h / 26) + 0.04 * Math.sin(h / 5.3 + ph) * Math.exp(-h / 60);
}
const betweenOf = (ratio) => 0.247 * (BASE * (ratio - 1)) ** 2 + 0.4;

const BASE_PAY = 150; // ₹/h, full-time take-home pay per hour
const WEEK_PAY = 2_050_000; // ₹ of take-home pay for the whole fleet in a week

/** Take-home pay per hour, PT / FT, after h hours (null in the first hours, like the value ratio). */
function payAt(algo, h) {
  if (h < 3) return null;
  const p = PROFILE[algo];
  const ph = (hashString(`${algo}:pay`) % 628) / 100;
  return p.pay + (1.08 - p.pay) * Math.exp(-h / 26) + 0.03 * Math.sin(h / 5.3 + ph) * Math.exp(-h / 60);
}

function resultRow(algo) {
  const p = PROFILE[algo];
  const a = ALGO_BY_ID[algo];
  const ratio = ratioAt(algo, HOURS);
  const between = betweenOf(ratio);
  const within = 160 * p.within;
  const rateFt = BASE * (0.97 + 0.06 * (p.value - 0.95));
  const pay = payAt(algo, HOURS);
  const payFt = BASE_PAY * (0.98 + 0.05 * (p.value - 0.95));
  return {
    algorithm: algo, name: a.name, family: a.family,
    total_value: round(WEEK_VALUE * p.value, 2),
    rate_ratio: round(ratio, 4),
    rate_between: round(between, 3),
    rate_var: round(between + within, 3),
    gini_rate: p.gini,
    util_var: p.util,
    util_adj_var: round(p.util * 0.8, 4),
    idle: p.idle,
    service_rate: p.service,
    served: Math.round(WEEK_SERVED * (p.service / 0.95)),
    rate_ft: round(rateFt, 2),
    rate_pt: round(rateFt * ratio, 2),
    pay_ratio: round(pay, 4),
    pay_ft: round(payFt, 2),
    pay_pt: round(payFt * pay, 2),
    pay_total: round(WEEK_PAY * (p.service / 0.95), 2),
  };
}

export function weekReplay(algo) {
  const p = PROFILE[algo];
  const frames = [];
  for (let h = 1; h <= HOURS; h += 1) { // one frame at the end of each hour, as the server writes them
    const ratio = ratioAt(algo, h);
    const pay = payAt(algo, h);
    frames.push({
      h,
      rate_ratio: ratio == null ? null : round(ratio, 4),
      rate_between: ratio == null ? null : round(betweenOf(ratio), 3),
      value: round(WEEK_VALUE * p.value * CUM[h], 2),
      served: Math.round(WEEK_SERVED * (p.service / 0.95) * CUM[h]),
      pay_ratio: pay == null ? null : round(pay, 4),
    });
  }
  const scatter = [];
  for (let k = 1; k <= HOURS / 6; k += 1) {
    const h = 6 * k;
    const ratio = ratioAt(algo, h) ?? 1.12;
    scatter.push(FLEET.map((d) => {
      const hours = hoursAt(d, h);
      const f = d.g === 0 ? 1 : d.g === 1 ? ratio : (1 + ratio) / 2;
      const earnings = hours * BASE * f * (1 + d.noise * p.within);
      return [round(hours, 2), round(Math.max(0, earnings), 1), d.g];
    }));
  }
  return { algorithm: algo, name: ALGO_BY_ID[algo].name, hours: HOURS, frames, scatter, row: resultRow(algo) };
}

export function comparePayload(a, b) {
  const A = weekReplay(a);
  const B = weekReplay(b);
  return {
    city: MOCK_CITY_META.id,
    currency: MOCK_CITY_META.currency,
    a, b, a_name: A.name, b_name: B.name, hours: HOURS,
    frames: A.frames.map((f, i) => {
      const part = ({ rate_ratio, rate_between, value, served, pay_ratio }) => ({ rate_ratio, rate_between, value, served, pay_ratio });
      return { h: f.h, a: part(f), b: part(B.frames[i]) };
    }),
    scatter: { a: A.scatter, b: B.scatter },
    summary: { a: A.row, b: B.row },
  };
}

export function resultsPayload() {
  return {
    city: MOCK_CITY_META.id,
    currency: MOCK_CITY_META.currency,
    created: '2024-03-04T09:00:00',
    rows: ALGORITHMS.map((a) => resultRow(a.id)),
    notes: [
      'Demo mode: these rows come from a simulated week in your browser, not from the offline experiments.',
      'Value (what the rules balance, the thesis measure): what a trip is worth minus the empty drive to the pickup.',
      `Pay (what drivers take home): ${Math.round(MOCK_CITY_META.tariff.driver_share * 100)}% of the fare.`,
      'Per-hour figures count only drivers with at least 2 hours online, as in the thesis metrics.',
      'Start the FairFare server to see the real results for New York, Chicago and Bengaluru.',
    ],
    research_reference: null,
  };
}
