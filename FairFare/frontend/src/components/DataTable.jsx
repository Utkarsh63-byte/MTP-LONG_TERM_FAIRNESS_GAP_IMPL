import { fmtNumber, fmtPct, groupName } from '../lib/format';

// Column names for the computed tables (the Learn guide). The thesis's money numbers per
// driver are value (what trips were worth minus the empty drives), not take-home pay.
const LABELS = {
  pickup_km: 'Pickup km', hours: 'Hours', hours_week: 'Hours this week',
  earned: 'Value so far', earnings: 'Value so far', earned_week: 'Value this week', rate: 'Value per hour',
  value: 'Value', trip_value: 'Trip value', deadhead_cost: 'Empty drive cost',
  pay_penalty: 'Pay penalty', pay_within: 'Pay penalty, within groups', pay_between: 'Pay penalty, between groups',
  access_penalty: 'Access penalty', future: 'Future value', rider: 'Rider term', score: 'Score',
  waited: 'Waited', share_of_wait: 'Share of the 2-minute wait',
  busy_share: 'Busy share', busy_hours: 'Busy hours', idle_hours: 'Idle hours',
  occupancy_slots: 'Busy time (five-minute slots)',
  group: 'Group', group_name: 'Group', driver: 'Driver', name: 'Driver',
};

export function headerLabel(key) {
  if (LABELS[key]) return LABELS[key];
  const s = String(key).replace(/_/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Readable cell text for any value in a computed table. */
export function cellText(key, v) {
  if (v == null) return '–';
  if (typeof v === 'boolean') return v ? '✓' : '–';
  if (key === 'group_name' && typeof v === 'string') return v.charAt(0).toUpperCase() + v.slice(1);
  if (typeof v === 'number') {
    if (!Number.isFinite(v)) return '–';
    if (key === 'group') return groupName(v);
    if (/share/.test(key) && Math.abs(v) <= 1) return fmtPct(v);
    if (Number.isInteger(v)) return fmtNumber(v);
    const a = Math.abs(v);
    if (a >= 100) return fmtNumber(v, 0);
    if (a >= 0.1) return fmtNumber(v, 1);
    return Number(v.toPrecision(2)).toString(); // keep small values readable: 0.012
  }
  if (typeof v === 'object') return Array.isArray(v) ? v.map((x) => cellText(key, x)).join(', ') : JSON.stringify(v);
  return String(v);
}

// bookkeeping columns that the row highlight or another column already shows
const ALWAYS_HIDE = ['driver_id', 'id', 'driver_col', 'chosen'];

/** A small table for computed rows ([{...}]), columns in first-seen key order. */
export function DataTable({ rows, highlight, dense = false, theme = 'light', hide = [] }) {
  if (!rows?.length) return null;
  const cols = [];
  const skip = new Set([...ALWAYS_HIDE, ...hide]);
  if (rows.some((r) => 'group_name' in r)) skip.add('group');
  for (const r of rows) for (const k of Object.keys(r)) if (!cols.includes(k) && !skip.has(k)) cols.push(k);
  const isHl = (r) => (highlight ? highlight(r) : r.chosen === true);
  const dark = theme === 'dark';
  return (
    <div className={`overflow-x-auto rounded-2xl ring-1 ${dark ? 'ring-white/10' : 'ring-black/[0.06]'}`}>
      <table className="w-full min-w-max text-left">
        <thead className={dark ? 'bg-white/[0.04] text-white/55' : 'bg-neutral-50 text-neutral-500'}>
          <tr>
            {cols.map((c, i) => (
              <th key={c} className={`${dense ? 'px-3 py-2' : 'px-4 py-2.5'} text-[11px] font-semibold uppercase tracking-wider ${i ? 'text-right' : ''}`}>{headerLabel(c)}</th>
            ))}
          </tr>
        </thead>
        <tbody className={dark ? 'divide-y divide-white/5' : 'divide-y divide-neutral-100'}>
          {rows.map((r, ri) => {
            const hl = isHl(r);
            return (
              <tr key={ri} className={hl ? (dark ? 'bg-accent/10' : 'bg-accent-50') : ''}>
                {cols.map((c, i) => (
                  <td key={c} className={`${dense ? 'px-3 py-1.5' : 'px-4 py-2'} text-[13px] tabular ${i ? 'text-right' : 'font-medium'} ${hl && !i ? 'font-semibold' : ''}`}>
                    {cellText(c, r[c])}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
