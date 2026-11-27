// Number and label formatting. Every number on screen goes through here so the
// whole app agrees: money in the session/city currency, hours with one
// decimal, ratios with two.

export const ACCENT = '#10B981';
export const GROUPS = [
  { id: 0, name: 'Full-time', short: 'FT', color: '#3B82F6' },
  { id: 1, name: 'Part-time', short: 'PT', color: '#F97316' },
  { id: 2, name: 'In-between', short: 'Mid', color: '#8B5CF6' },
];
const NO_GROUP = { id: -1, name: 'Driver', short: '–', color: '#9CA3AF' };
export const DASH = '–';

export const FAMILIES = {
  apps: { name: 'Used by apps', short: 'Apps', color: '#94A3B8' },
  paper: { name: 'From papers', short: 'Papers', color: '#64748B' },
  yours: { name: 'FairFare (the thesis)', short: 'FairFare', color: ACCENT },
  new: { name: 'New extensions', short: 'New', color: '#06B6D4' },
};

const ok = (x) => typeof x === 'number' && Number.isFinite(x);

export function group(g) {
  return GROUPS[g] ?? NO_GROUP;
}
export const groupColor = (g) => group(g).color;
export const groupName = (g) => group(g).name;
export const familyColor = (f) => FAMILIES[f]?.color ?? '#94A3B8';

function locale(currency) {
  return currency === '₹' ? 'en-IN' : 'en-US';
}

export function fmtNumber(x, digits = 0, currency) {
  if (!ok(x)) return DASH;
  return x.toLocaleString(locale(currency), {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

/** Money: "$12.40", "$1,235", "₹12,34,567", "-$3.20". */
export function fmtMoney(x, currency = '$', { decimals } = {}) {
  if (!ok(x)) return DASH;
  const cur = currency || '$';
  let d = decimals;
  if (d == null) d = cur === '₹' ? 0 : Math.abs(x) < 1000 ? 2 : 0;
  const body = fmtNumber(Math.abs(x), d, cur);
  const neg = x < 0 && body.replace(/[0.,]/g, '') !== '';
  return `${neg ? '-' : ''}${cur}${body}`;
}

/** Short money for tiles: "$48.9k", "$2.34M", "₹4.89 L", "₹1.23 Cr". */
export function fmtMoneyCompact(x, currency = '$') {
  if (!ok(x)) return DASH;
  const cur = currency || '$';
  const a = Math.abs(x);
  const sign = x < 0 ? '-' : '';
  const sig = (v) => Number(v.toPrecision(3)).toString();
  if (cur === '₹') {
    if (a >= 1e7) return `${sign}${cur}${sig(a / 1e7)} Cr`;
    if (a >= 1e5) return `${sign}${cur}${sig(a / 1e5)} L`;
  } else if (a >= 1e6) {
    return `${sign}${cur}${sig(a / 1e6)}M`;
  }
  if (a >= 1e3) return `${sign}${cur}${sig(a / 1e3)}k`;
  return fmtMoney(x, cur, { decimals: 0 });
}

/** Pay per hour: "$31.20/h", "₹105/h". */
export function fmtRate(x, currency = '$') {
  if (!ok(x)) return DASH;
  return `${fmtMoney(x, currency)}/h`;
}

export function fmtHours(h, { unit = true } = {}) {
  if (!ok(h)) return DASH;
  const s = h.toFixed(1);
  return unit ? `${s} h` : s;
}

export function fmtRatio(r) {
  if (!ok(r)) return DASH;
  return r.toFixed(2);
}

export function fmtPct(x, digits = 0) {
  if (!ok(x)) return DASH;
  return `${(x * 100).toFixed(digits)}%`;
}

export function fmtKm(km) {
  if (!ok(km)) return DASH;
  return `${km.toFixed(1)} km`;
}

/** Distances that can be large (beyond the service area): "6.2 km", "312 km". */
export function fmtKmLong(km) {
  if (!ok(km)) return DASH;
  return Math.abs(km) >= 100 ? `${Math.round(km)} km` : fmtKm(km);
}

export function fmtMin(min) {
  if (!ok(min)) return DASH;
  if (min < 1) return '<1 min';
  const m = Math.round(min);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')} min`;
}

/** Three significant digits, grouping above 100: variances and the like. */
export function fmtSig(x, sig = 3) {
  if (!ok(x)) return DASH;
  if (x === 0) return '0';
  if (Math.abs(x) >= 100) return fmtNumber(x, 0);
  const s = Number.isInteger(sig) && sig > 0 && sig <= 21 ? sig : 3; // used as a column formatter too
  return Number(x.toPrecision(s)).toString();
}

export function fmtSigned(x, digits = 1) {
  if (!ok(x)) return DASH;
  const s = Math.abs(x).toFixed(digits);
  if (Number(s) === 0) return (0).toFixed(digits);
  return `${x > 0 ? '+' : '−'}${s}`;
}

export function initials(name) {
  if (!name || typeof name !== 'string') return '?';
  const parts = name.replace(/[^\p{L}\s]/gu, ' ').trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return '?';
  return parts.slice(0, 2).map((p) => p[0].toUpperCase()).join('');
}

/** "Ramesh Kumar" -> "Ramesh", "Maria C." -> "Maria"; "Driver 12" stays whole (as the server does). */
export function firstName(name) {
  const parts = String(name || '').trim().split(/\s+/);
  if (parts.length >= 2 && /^\p{L}+$/u.test(parts[1].replace(/\.$/, ''))) return parts[0];
  return String(name || '').trim();
}

/** "Ramesh Kumar" -> "Ramesh K."; names that are already short stay as they are (as the server does). */
export function shortName(name) {
  const parts = String(name || '').trim().split(/\s+/);
  const last = parts[parts.length - 1] ?? '';
  if (parts.length >= 2 && /^\p{L}+$/u.test(last) && last.length > 2) return `${parts.slice(0, -1).join(' ')} ${last[0]}.`;
  return String(name || '').trim();
}

/** PT/FT pay-per-hour ratio: 1.00 is fair. */
export function ratioTone(r) {
  if (!ok(r)) return 'none';
  const d = Math.abs(r - 1);
  if (d <= 0.1) return 'good';
  if (d <= 0.25) return 'warn';
  return 'bad';
}

export const TONE_COLOR = { good: ACCENT, warn: '#F59E0B', bad: '#EF4444', none: '#9CA3AF' };

export function splitClock(clock) {
  if (!clock || typeof clock !== 'string') return { day: '', time: '--:--' };
  const m = clock.trim().match(/^(\S+)\s+(\d{1,2}:\d{2})$/);
  if (m) return { day: m[1], time: m[2] };
  return { day: '', time: clock.trim() };
}

const WEEKDAY = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTH = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const ISO = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/;

/** The parts of an ISO date-time as written (the city's own wall clock, never the browser's zone). */
function isoParts(iso) {
  const m = typeof iso === 'string' ? iso.match(ISO) : null;
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  return { y, mo, d, hh: m[4] ?? '00', mm: m[5] ?? '00', wd: new Date(Date.UTC(y, mo - 1, d)).getUTCDay() };
}

/** "Sun 09:59" from the city's local time ("2026-11-15T09:59:26-05:00"). */
export function fmtLocalClock(iso) {
  const p = isoParts(iso);
  return p ? `${WEEKDAY[p.wd]} ${p.hh}:${p.mm}` : DASH;
}

/** "Sun 27 Mar 2016": the day of trip data a session replays (from Session.sim_iso). */
export function fmtDataDay(iso) {
  const p = isoParts(iso);
  return p ? `${WEEKDAY[p.wd]} ${p.d} ${MONTH[p.mo - 1]} ${p.y}` : DASH;
}

/**
 * The day of data at the session's simulated time now: the window's first day plus the whole
 * days of `t` (t counts seconds from that day's 00:00), so it moves on past midnight.
 */
export function sessionDataDay(session) {
  const p = isoParts(session?.data_window?.[0]);
  if (!p || !Number.isFinite(session?.t)) return fmtDataDay(session?.sim_iso);
  const ms = Date.UTC(p.y, p.mo - 1, p.d) + Math.floor(session.t / 86400) * 86400000;
  return fmtDataDay(new Date(ms).toISOString());
}

/** "Day 2 · 06:00" for an hour of the week (0..168). */
export function weekHourLabel(h) {
  if (!ok(h)) return DASH;
  const day = Math.min(6, Math.floor(h / 24));
  const hh = Math.floor(h - day * 24);
  return `Day ${day + 1} · ${String(hh).padStart(2, '0')}:00`;
}

export function plural(n, one, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}
