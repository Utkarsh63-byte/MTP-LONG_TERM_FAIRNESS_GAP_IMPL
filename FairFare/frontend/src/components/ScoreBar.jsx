import { fmtNumber } from '../lib/format';

// score = value - pay penalty - access penalty + future value + rider term (the names the
// decision sheet uses; the rider term is FairFare + riders' only, 0 for every other rule)
export const PARTS = [
  { key: 'value', label: 'Value', color: '#0A0A0A', dark: '#E5E7EB' },
  { key: 'pay', label: 'Pay penalty', color: '#E11D48', dark: '#FB7185' },
  { key: 'access', label: 'Access penalty', color: '#D97706', dark: '#FBBF24' },
  { key: 'future', label: 'Future value', color: '#0891B2', dark: '#22D3EE' },
  { key: 'rider', label: 'Rider term', color: '#7C3AED', dark: '#A78BFA' },
];

/** Signed contributions of one candidate: value - pay - access + future + rider. */
export function contributions({ value = 0, pay = 0, access = 0, future = 0, rider = 0 }) {
  return { value, pay: -pay, access: -access, future, rider };
}

/** The widest negative and positive stacks across candidates (shared scale). */
export function scoreScale(cands) {
  let neg = 0;
  let pos = 0;
  for (const c of cands) {
    const k = contributions({ value: c.value, pay: c.pay_penalty, access: c.access_penalty, future: c.future, rider: c.rider });
    let n = 0;
    let p = 0;
    for (const v of Object.values(k)) {
      if (v < 0) n -= v;
      else p += v;
    }
    neg = Math.max(neg, n);
    pos = Math.max(pos, p);
  }
  return { neg, pos: pos || 1 };
}

/**
 * Diverging bar: what adds to the score grows right of zero, what takes away
 * grows left. One colour per part, so the reason for a choice is visible.
 */
export function ScoreBar({ value, pay, access, future, rider = 0, scale, theme = 'light', height = 8 }) {
  const sc = typeof scale === 'number' ? { neg: scale, pos: scale } : scale || scoreScale([{ value, pay_penalty: pay, access_penalty: access, future, rider }]);
  const span = sc.neg + sc.pos || 1;
  const zero = (sc.neg / span) * 100;
  const k = contributions({ value, pay, access, future, rider });
  let right = zero;
  let left = zero;
  const segs = PARTS.map((p) => {
    const v = k[p.key] || 0;
    const w = (Math.abs(v) / span) * 100;
    let x;
    if (v >= 0) { x = right; right += w; } else { left -= w; x = left; }
    return { ...p, v, x, w };
  });
  const dark = theme === 'dark';
  const riderText = rider ? `, rider term ${fmtNumber(rider, 1)}` : '';
  const label = `value ${fmtNumber(value, 1)}, pay penalty ${fmtNumber(pay, 1)}, access penalty ${fmtNumber(access, 1)}, future value ${fmtNumber(future, 1)}${riderText}, score ${fmtNumber(value - pay - access + future + (rider || 0), 1)}`;
  return (
    <div
      data-testid="score-bar"
      role="img"
      aria-label={label}
      title={label}
      className={`relative w-full overflow-hidden rounded-full ${dark ? 'bg-white/[0.06]' : 'bg-neutral-100'}`}
      style={{ height }}
    >
      {segs.map((s) => (
        <span
          key={s.key}
          data-part={s.key}
          className="absolute inset-y-0 transition-all duration-500 ease-out"
          style={{ left: `${s.x}%`, width: `${s.w}%`, background: dark ? s.dark : s.color, opacity: s.v < 0 ? 0.55 : 1 }}
        />
      ))}
      <span aria-hidden className={`absolute inset-y-0 w-px ${dark ? 'bg-white/60' : 'bg-neutral-900/60'}`} style={{ left: `${zero}%` }} />
    </div>
  );
}

/** The legend; the rider term only when some candidate has one (FairFare + riders). */
export function ScoreLegend({ theme = 'light', rider = false }) {
  const dark = theme === 'dark';
  return (
    <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] ${dark ? 'text-white/55' : 'text-neutral-500'}`}>
      {PARTS.filter((p) => rider || p.key !== 'rider').map((p) => (
        <span key={p.key} className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full" style={{ background: dark ? p.dark : p.color }} />
          {p.label}
        </span>
      ))}
      <span className="opacity-70">· parts left of the line lower the score</span>
    </div>
  );
}
