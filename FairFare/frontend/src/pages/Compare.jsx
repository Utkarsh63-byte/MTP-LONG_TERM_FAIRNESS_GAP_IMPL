import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ArrowLeftRight, Pause, Play, Scale } from 'lucide-react';
import { useAsync, useBackend, useSession } from '../api/backend';
import { SiteLayout, PageHeader, Card, EmptyState } from '../components/SiteLayout';
import { ErrorBox } from '../components/ErrorBox';
import { Skeleton } from '../components/Skeleton';
import { LineChart } from '../charts/LineChart';
import { ScatterPlot } from '../charts/ScatterPlot';
import {
  FAMILIES, GROUPS, TONE_COLOR, fmtMoneyCompact, fmtNumber, fmtPct, fmtRate, fmtRatio, fmtSig,
  groupColor, ratioTone, weekHourLabel,
} from '../lib/format';
import { FAMILY_ORDER } from '../api/contract';

const A_COLOR = '#F97316';
const B_COLOR = '#10B981';

/** Hour of the k-th scatter frame (one every 6 h, ending at the week's last hour). */
export function frameHours(n, hours = 168, step = 6) {
  const offset = n * step > hours ? 0 : step;
  return Array.from({ length: n }, (_, k) => offset + k * step);
}

/**
 * The frame for hour h: the last frame whose `h` is at most h (the server's
 * frames are h = 1..168, one at the end of each hour), or null before the first.
 */
export function frameAtHour(frames, h) {
  let best = null;
  for (const f of frames || []) {
    if (f.h <= h + 1e-9) best = f;
    else break;
  }
  return best;
}

/** Points at hour h, interpolated between the 6-hour frames (same driver order). */
export function scatterAt(frames, h, hours = 168) {
  if (!frames?.length) return [];
  const hs = frameHours(frames.length, hours);
  if (h <= hs[0]) {
    const f = hs[0] > 0 ? Math.max(0, h / hs[0]) : 1;
    return frames[0].map(([x, y, g]) => [x * f, y * f, g]);
  }
  let k = hs.findIndex((x) => x > h) - 1;
  if (k < 0) k = hs.length - 1;
  const A = frames[k];
  const B = frames[Math.min(k + 1, frames.length - 1)];
  if (k === hs.length - 1 || A.length !== B.length) return A;
  const f = (h - hs[k]) / (hs[k + 1] - hs[k]);
  return A.map(([x, y, g], i) => [x + (B[i][0] - x) * f, y + (B[i][1] - y) * f, g]);
}

// value = what a trip is worth minus the empty drive (the thesis measure the rules balance);
// take-home pay = the drivers' share of the fares
const ROWS = [
  { key: 'total_value', label: 'Total value', fmt: fmtMoneyCompact, better: 'up', rel: true },
  { key: 'rate_ratio', label: 'Value per hour, PT ÷ FT (thesis measure)', fmt: fmtRatio, better: 'one' },
  { key: 'pay_ratio', label: 'Take-home pay per hour, PT ÷ FT', fmt: fmtRatio, better: 'one' },
  { key: 'rate_between', label: 'Between-group variance of value per hour', chip: 'Between-group variance', fmt: fmtSig, better: 'down', rel: true },
  { key: 'rate_var', label: 'Variance of value per hour', fmt: fmtSig, better: 'down', rel: true },
  { key: 'gini_rate', label: 'Gini of value per hour', fmt: (x) => (Number.isFinite(x) ? x.toFixed(3) : '–'), better: 'down', rel: true },
  { key: 'util_var', label: 'Busy-share variance', fmt: fmtSig, better: 'down', rel: true },
  { key: 'service_rate', label: 'Service rate', fmt: (x) => fmtPct(x, 1), better: 'up', points: true },
  { key: 'served', label: 'Rides served', fmt: (x) => fmtNumber(x), better: 'up', rel: true },
  { key: 'idle', label: 'Drivers with no trips', fmt: (x) => fmtNumber(x), better: 'down', count: true },
  { key: 'rate_ft', label: 'Full-time value per hour', money: true },
  { key: 'rate_pt', label: 'Part-time value per hour', money: true },
  { key: 'pay_ft', label: 'Full-time take-home pay per hour', money: true },
  { key: 'pay_pt', label: 'Part-time take-home pay per hour', money: true },
  { key: 'pay_total', label: 'Take-home pay, all drivers', fmt: fmtMoneyCompact, rel: true },
];
const row = (key) => ROWS.find((r) => r.key === key);

/** The change from rule A to rule B for a week-totals row: {text, good}. */
export function change(row, a, b, currency) {
  if (!Number.isFinite(a) || !Number.isFinite(b)) return { text: '–', good: null };
  let good = null;
  if (row.better === 'up') good = b > a;
  if (row.better === 'down') good = b < a;
  if (row.better === 'one') good = Math.abs(b - 1) < Math.abs(a - 1);
  const sign = (d) => (d > 0 ? '+' : d < 0 ? '−' : '');
  if (row.points) {
    const d = (b - a) * 100;
    return { text: `${sign(d)}${Math.abs(d).toFixed(1)} pt`, good: Math.abs(d) < 0.05 ? null : good };
  }
  if (row.money) {
    const d = b - a;
    return { text: `${sign(d)}${fmtRate(Math.abs(d), currency)}`, good: null };
  }
  if (row.count) {
    const d = b - a;
    return { text: d === 0 ? '0' : `${sign(d)}${fmtNumber(Math.abs(d))}`, good: d === 0 ? null : good };
  }
  if (row.rel && a !== 0) {
    const pct = ((b - a) / Math.abs(a)) * 100;
    const abs = Math.abs(pct);
    // whole percents from 10%, but never "100%" for a change that is not 100% (99.7% stays 99.7%)
    const whole = abs >= 10 && !(Math.round(abs) === 100 && Math.abs(abs - 100) > 1e-9);
    return { text: `${pct > 0 ? '+' : pct < 0 ? '−' : ''}${whole ? Math.round(abs) : abs.toFixed(1)}%`, good: abs < 0.05 ? null : good };
  }
  const d = b - a;
  return { text: `${d > 0 ? '+' : d < 0 ? '−' : ''}${Math.abs(d).toFixed(2)}`, good: Math.abs(d) < 1e-9 ? null : good };
}

function AlgoSelect({ label, value, onChange, algorithms, color }) {
  const grouped = {};
  for (const a of algorithms || []) (grouped[a.family] ||= []).push(a);
  return (
    <label className="flex min-w-0 flex-1 flex-col gap-1">
      <span className="flex items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wider text-neutral-500">
        <span className="h-2 w-2 rounded-full" style={{ background: color }} />{label}
      </span>
      <select value={value} onChange={(e) => onChange(e.target.value)}
        className="h-11 w-full min-w-0 cursor-pointer rounded-xl bg-white px-3 text-[14px] font-semibold shadow-sm ring-1 ring-black/10 outline-none focus:ring-2 focus:ring-neutral-950">
        {FAMILY_ORDER.filter((f) => grouped[f]).map((f) => (
          <optgroup key={f} label={FAMILIES[f]?.name ?? f}>
            {grouped[f].map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </optgroup>
        ))}
        {!algorithms && <option value={value}>{value}</option>}
      </select>
    </label>
  );
}

export default function Compare() {
  const backend = useBackend();
  const [params, setParams] = useSearchParams();
  const { session } = useSession();
  const cities = useAsync(() => backend.cities(), [backend]);
  const city = params.get('city') || session?.city || cities.data?.[0]?.id || null;
  const a = params.get('a') || 'kang';
  const b = params.get('b') || 'ours';
  const set = (k, v) => setParams({ ...Object.fromEntries(params), [k]: v }, { replace: true });
  const algos = useAsync(() => (city ? backend.algorithms(city) : Promise.resolve(null)), [backend, city]);
  const cmp = useAsync(() => (city ? backend.compare(city, a, b) : Promise.resolve(null)), [backend, city, a, b]);
  const data = cmp.data;
  const currency = data?.currency ?? '$';
  const hours = data?.hours ?? 168;

  const [h, setH] = useState(hours);
  const [playing, setPlaying] = useState(false);
  useEffect(() => { setH(hours); setPlaying(false); }, [data, hours]);
  const raf = useRef(0);
  useEffect(() => {
    if (!playing) return undefined;
    let last = performance.now();
    const tick = (now) => {
      const dt = (now - last) / 1000;
      last = now;
      setH((x) => {
        const next = x + dt * 14;
        if (next >= hours) { setPlaying(false); return hours; }
        return next;
      });
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [playing, hours]);

  const domains = useMemo(() => {
    if (!data) return null;
    const last = [...(data.scatter.a.at(-1) ?? []), ...(data.scatter.b.at(-1) ?? [])];
    const xMax = Math.max(1, ...last.map((p) => p[0])) * 1.05;
    const yMax = Math.max(1, ...last.map((p) => p[1])) * 1.08;
    return { x: [0, xMax], y: [0, yMax] };
  }, [data]);

  const frameAt = (side) => (data ? frameAtHour(data.frames, h)?.[side] ?? null : null);
  const ratioSeries = useMemo(() => (data ? [
    { id: 'a', color: A_COLOR, points: data.frames.map((f) => [f.h, f.a.rate_ratio]) },
    { id: 'b', color: B_COLOR, points: data.frames.map((f) => [f.h, f.b.rate_ratio]) },
  ] : []), [data]);
  const betweenSeries = useMemo(() => (data ? [
    { id: 'a', color: A_COLOR, points: data.frames.map((f) => [f.h, f.a.rate_between]) },
    { id: 'b', color: B_COLOR, points: data.frames.map((f) => [f.h, f.b.rate_between]) },
  ] : []), [data]);
  const dayTicks = [0, 24, 48, 72, 96, 120, 144, 168];

  const head = data?.summary;
  const ra = head?.a?.rate_ratio;
  const rb = head?.b?.rate_ratio;
  const pa = head?.a?.pay_ratio;
  const pb = head?.b?.pay_ratio;

  return (
    <SiteLayout>
      <PageHeader eyebrow="Offline week replay" title="Compare">
        Two dispatch rules on the same test week: same riders, same drivers, same traffic. Only the rule changes.
      </PageHeader>

      <Card className="mb-6 !p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end">
          <div className="flex flex-col gap-1">
            <span className="text-[11.5px] font-semibold uppercase tracking-wider text-neutral-500">City</span>
            <div className="flex flex-wrap gap-1.5">
              {cities.data?.map((c) => (
                <button key={c.id} type="button" onClick={() => set('city', c.id)}
                  className={`h-11 rounded-xl px-4 text-[14px] font-semibold transition ${c.id === city ? 'bg-neutral-950 text-white' : 'bg-white ring-1 ring-black/10 hover:ring-black/30'}`}>
                  {c.name}
                </button>
              ))}
              {!cities.data && <Skeleton className="h-11 w-48" rounded="rounded-xl" />}
            </div>
          </div>
          <div className="flex min-w-0 flex-1 items-end gap-2">
            <AlgoSelect label="Rule A" value={a} onChange={(v) => set('a', v)} algorithms={algos.data} color={A_COLOR} />
            <button type="button" aria-label="Swap rules" onClick={() => setParams({ ...Object.fromEntries(params), a: b, b: a }, { replace: true })}
              className="mb-0.5 grid h-10 w-10 shrink-0 place-items-center rounded-full bg-white shadow-sm ring-1 ring-black/10 transition hover:bg-neutral-50">
              <ArrowLeftRight size={16} />
            </button>
            <AlgoSelect label="Rule B" value={b} onChange={(v) => set('b', v)} algorithms={algos.data} color={B_COLOR} />
          </div>
        </div>
      </Card>

      {cmp.error ? (
        cmp.error.status === 404 ? (
          <EmptyState icon={Scale} title="No offline results for this pair yet"
            action={<button type="button" onClick={cmp.reload} className="rounded-full bg-neutral-950 px-5 py-2.5 text-[14px] font-semibold text-white">Try again</button>}>
            {cmp.error.message} Run the offline experiments for this city (fairfare.experiments), then reload.
          </EmptyState>
        ) : <ErrorBox error={cmp.error} onRetry={cmp.reload} title="Could not load the comparison" />
      ) : !data ? (
        <div className="space-y-4"><Skeleton className="h-28" rounded="rounded-3xl" /><div className="grid gap-4 md:grid-cols-2"><Skeleton className="h-80" rounded="rounded-3xl" /><Skeleton className="h-80" rounded="rounded-3xl" /></div></div>
      ) : (
        <div className="space-y-6">
          <Card className="!p-7">
            <div data-testid="compare-headline" className="text-[15px] font-semibold text-neutral-500">
              Value per hour, PT ÷ FT (thesis measure):{' '}
              <span className="whitespace-nowrap text-[40px] font-extrabold tracking-tight tabular sm:text-[52px]">
                <span style={{ color: TONE_COLOR[ratioTone(ra)] }}>{fmtRatio(ra)}</span>
                <span className="mx-3 text-neutral-300">→</span>
                <span style={{ color: TONE_COLOR[ratioTone(rb)] }}>{fmtRatio(rb)}</span>
              </span>
            </div>
            <div data-testid="compare-pay" className="mt-1 text-[17px] font-semibold text-neutral-700 tabular">
              Take-home pay: {fmtRatio(pa)} → {fmtRatio(pb)}
            </div>
            <p className="mt-2 text-[14px] text-neutral-500">
              <span className="font-semibold" style={{ color: A_COLOR }}>{data.a_name}</span> → <span className="font-semibold" style={{ color: B_COLOR }}>{data.b_name}</span>
            </p>
            <p className="mt-1 max-w-3xl text-[13px] leading-relaxed text-neutral-500">
              Each number is the part-time drivers' average per hour divided by the full-time drivers' (1.00 = equal).
              Value: what a trip is worth minus the empty drive to the pickup, the measure the rules balance.
              Take-home pay: the drivers' share of the fares.
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              {['total_value', 'rate_between', 'service_rate'].map(row).map((r) => {
                const c = change(r, head.a[r.key], head.b[r.key], currency);
                return (
                  <span key={r.key} className="inline-flex items-center gap-2 rounded-full bg-neutral-100 px-3.5 py-1.5 text-[13px]">
                    <span className="text-neutral-500">{r.chip ?? r.label}</span>
                    <span className="font-semibold tabular">{(r.fmt ? r.fmt(head.a[r.key], currency) : '')} → {(r.fmt ? r.fmt(head.b[r.key], currency) : '')}</span>
                    <span className={`font-bold tabular ${c.good == null ? 'text-neutral-500' : c.good ? 'text-accent-600' : 'text-rose-600'}`}>{c.text}</span>
                  </span>
                );
              })}
            </div>
          </Card>

          <Card className="!p-5">
            <div className="flex items-center gap-4">
              <button type="button" aria-label={playing ? 'Pause' : 'Play the week'}
                onClick={() => { if (!playing && h >= hours - 0.01) setH(0); setPlaying((p) => !p); }}
                className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-neutral-950 text-white transition active:scale-95">
                {playing ? <Pause size={18} fill="currentColor" /> : <Play size={18} fill="currentColor" className="ml-0.5" />}
              </button>
              <div className="min-w-0 flex-1">
                <div className="mb-2 flex items-baseline justify-between">
                  <span className="text-[15px] font-bold tabular">{weekHourLabel(h)}</span>
                  <span className="text-[12.5px] text-neutral-500 tabular">hour {Math.round(h)} of {hours}</span>
                </div>
                <input
                  type="range" min={0} max={hours} step={0.5} value={h}
                  aria-label="Hour of the week"
                  onChange={(e) => { setPlaying(false); setH(Number(e.target.value)); }}
                  className="ff-range w-full"
                  style={{ '--pct': `${(h / hours) * 100}%` }}
                />
              </div>
            </div>
          </Card>

          <div className="grid gap-4 md:grid-cols-2">
            {[['a', data.a_name, A_COLOR], ['b', data.b_name, B_COLOR]].map(([side, name, color]) => {
              const pts = scatterAt(data.scatter[side], h, hours);
              const f = frameAt(side);
              return (
                <Card key={side} className="!p-5">
                  <div className="mb-1 flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wider text-neutral-500"><span className="h-2 w-2 rounded-full" style={{ background: color }} />Rule {side.toUpperCase()}</div>
                      <div className="truncate text-[16px] font-bold tracking-tight">{name}</div>
                    </div>
                    <div className="text-right">
                      <div data-testid={`now-${side}`} className="text-[24px] font-extrabold leading-none tabular" style={{ color: TONE_COLOR[ratioTone(f?.rate_ratio)] }}>{fmtRatio(f?.rate_ratio)}</div>
                      <div className="text-[11px] text-neutral-500">value PT ÷ FT, this hour</div>
                      <div data-testid={`now-pay-${side}`} className="mt-0.5 text-[11.5px] font-semibold text-neutral-700 tabular">take-home pay {fmtRatio(f?.pay_ratio)}</div>
                    </div>
                  </div>
                  <ScatterPlot
                    points={pts.map(([x, y, g], i) => ({ id: i, x, y, color: groupColor(g) }))}
                    xDomain={domains.x} yDomain={domains.y} height={260}
                    xLabel="Hours online" yLabel={`Value so far (${currency})`}
                    yFormat={(v) => fmtMoneyCompact(v, currency).replace(currency, '')}
                    title={`${name}: hours online against value so far, one dot per driver`}
                  />
                </Card>
              );
            })}
          </div>
          <div className="flex justify-center gap-4 text-[12.5px] text-neutral-500">
            {GROUPS.map((g) => <span key={g.id} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: g.color }} />{g.name}</span>)}
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <Card className="!p-5">
              <h3 className="mb-3 text-[14px] font-bold">Value per hour, PT ÷ FT, over the week</h3>
              <LineChart series={ratioSeries} height={190} xDomain={[0, hours]} xTicks={dayTicks} xFormat={(v) => (v === 168 ? '' : `D${v / 24 + 1}`)} yFormat={(v) => v.toFixed(2)} refY={1} refLabel="1.00 = equal" cursorX={h} title="Value per hour, part-time ÷ full-time, over the week" />
            </Card>
            <Card className="!p-5">
              <h3 className="mb-3 text-[14px] font-bold">Between-group variance of value per hour, over the week</h3>
              <LineChart series={betweenSeries} height={190} xDomain={[0, hours]} xTicks={dayTicks} xFormat={(v) => (v === 168 ? '' : `D${v / 24 + 1}`)} yFormat={fmtSig} cursorX={h} title="Between-group variance of value per hour over the week" />
            </Card>
          </div>

          <Card className="!p-0 overflow-hidden">
            <table className="w-full text-left text-[14px]">
              <thead className="bg-neutral-50 text-[11.5px] font-semibold uppercase tracking-wider text-neutral-500">
                <tr>
                  <th className="px-5 py-3">Week totals</th>
                  <th className="px-5 py-3 text-right"><span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: A_COLOR }} />Rule A</span></th>
                  <th className="px-5 py-3 text-right"><span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: B_COLOR }} />Rule B</span></th>
                  <th className="px-5 py-3 text-right">Change</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100">
                {ROWS.map((r) => {
                  const fa = r.money ? (v) => fmtRate(v, currency) : (v) => r.fmt(v, currency);
                  const c = change(r, head.a[r.key], head.b[r.key], currency);
                  return (
                    <tr key={r.key}>
                      <td className="px-5 py-2.5 font-medium">{r.label}</td>
                      <td className="px-5 py-2.5 text-right tabular">{fa(head.a[r.key])}</td>
                      <td className="px-5 py-2.5 text-right font-semibold tabular">{fa(head.b[r.key])}</td>
                      <td className={`px-5 py-2.5 text-right font-semibold tabular ${c.good == null ? 'text-neutral-400' : c.good ? 'text-accent-600' : 'text-rose-600'}`}>{c.text}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Card>
        </div>
      )}
    </SiteLayout>
  );
}
