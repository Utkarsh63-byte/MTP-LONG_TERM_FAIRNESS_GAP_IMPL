import { useSearchParams } from 'react-router-dom';
import { BarChart3, BookMarked, Info } from 'lucide-react';
import { useAsync, useBackend, useSession } from '../api/backend';
import { SiteLayout, PageHeader, Card, EmptyState } from '../components/SiteLayout';
import { ErrorBox } from '../components/ErrorBox';
import { Skeleton } from '../components/Skeleton';
import { BarChart } from '../charts/BarChart';
import {
  FAMILIES, fmtMoneyCompact, fmtNumber, fmtPct, fmtRate, fmtRatio, fmtSig, familyColor,
} from '../lib/format';
import { FAMILY_ORDER } from '../api/contract';

// Value/h = value per hour (what a trip is worth minus the empty drive; the thesis measure the
// rules balance); Pay/h = take-home pay per hour (the drivers' share of the fares)
const COLS = [
  { key: 'total_value', label: 'Total value', fmt: (v, c) => fmtMoneyCompact(v, c), best: 'max' },
  { key: 'rate_ratio', label: 'Value/h PT ÷ FT', title: 'Value per hour, PT ÷ FT (thesis measure)', fmt: fmtRatio, best: 'one' },
  { key: 'pay_ratio', label: 'Pay/h PT ÷ FT', title: 'Take-home pay per hour, PT ÷ FT', fmt: fmtRatio, best: 'one' },
  { key: 'rate_between', label: 'Between var.', title: 'Between-group variance of value per hour', fmt: fmtSig, best: 'min' },
  { key: 'rate_var', label: 'Value/h var.', title: 'Variance of value per hour', fmt: fmtSig, best: 'min' },
  { key: 'gini_rate', label: 'Gini', title: 'Gini of value per hour', fmt: (v) => (Number.isFinite(v) ? v.toFixed(3) : '–'), best: 'min' },
  { key: 'util_var', label: 'Busy var.', title: 'Variance of the busy share (time on trips ÷ time online)', fmt: fmtSig, best: 'min' },
  { key: 'service_rate', label: 'Served %', fmt: (v) => fmtPct(v, 1), best: 'max' },
  { key: 'served', label: 'Rides', fmt: (v) => fmtNumber(v), best: 'max' },
  { key: 'rate_ft', label: 'FT value/h', title: 'Full-time value per hour', fmt: (v, c) => fmtRate(v, c) },
  { key: 'rate_pt', label: 'PT value/h', title: 'Part-time value per hour', fmt: (v, c) => fmtRate(v, c) },
];

// the thesis's Table 1 (distance units): the same labels and number formats as the main table
const REF_COLS = [
  { key: 'total_utility', label: 'Total value', fmt: (v) => fmtNumber(v) },
  { key: 'rate_group_ratio', label: 'Value/h PT ÷ FT', fmt: fmtRatio },
  { key: 'rate_var_between', label: 'Between var.', fmt: fmtSig },
  { key: 'rate_var', label: 'Value/h var.', fmt: fmtSig },
  { key: 'util_var', label: 'Busy var.', fmt: fmtSig },
];

function ReferenceTable({ rows }) {
  return (
    <div className="overflow-x-auto rounded-2xl ring-1 ring-black/[0.06]">
      <table className="w-full min-w-[640px] text-left text-[13.5px]">
        <thead className="bg-neutral-50 text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
          <tr>
            <th className="px-4 py-2.5">Method</th>
            {REF_COLS.map((c) => <th key={c.key} className="px-4 py-2.5 text-right">{c.label}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-neutral-100">
          {rows.map((r) => {
            const ours = /^ours\b/i.test(r.method);
            return (
              <tr key={r.method} className={ours ? 'bg-accent-50/70' : ''}>
                <td className={`px-4 py-2 ${ours ? 'font-bold' : 'font-medium'}`}>{r.method}</td>
                {REF_COLS.map((c) => <td key={c.key} className="px-4 py-2 text-right tabular">{c.fmt(r[c.key])}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function bestOf(rows, col) {
  const vals = rows.map((r) => r[col.key]).filter(Number.isFinite);
  if (!vals.length || !col.best) return null;
  if (col.best === 'max') return Math.max(...vals);
  if (col.best === 'min') return Math.min(...vals);
  return vals.reduce((b, v) => (Math.abs(v - 1) < Math.abs(b - 1) ? v : b));
}

export default function Results() {
  const backend = useBackend();
  const [params, setParams] = useSearchParams();
  const { session } = useSession();
  const cities = useAsync(() => backend.cities(), [backend]);
  const city = params.get('city') || session?.city || cities.data?.[0]?.id || null;
  const res = useAsync(() => (city ? backend.results(city) : Promise.resolve(null)), [backend, city]);
  const d = res.data;
  const currency = d?.currency ?? '$';
  const rows = d ? [...d.rows].sort((a, b) => FAMILY_ORDER.indexOf(a.family) - FAMILY_ORDER.indexOf(b.family)) : [];
  const bars = (key) => rows.map((r) => ({ id: r.algorithm, label: r.name, value: r[key], color: familyColor(r.family), highlight: r.family === 'yours' }));

  return (
    <SiteLayout wide>
      <PageHeader eyebrow="Offline experiments" title="Results"
        right={(
          <div className="flex flex-wrap gap-1.5">
            {cities.data?.map((c) => (
              <button key={c.id} type="button" onClick={() => setParams({ city: c.id }, { replace: true })}
                className={`h-10 rounded-xl px-4 text-[14px] font-semibold transition ${c.id === city ? 'bg-neutral-950 text-white' : 'bg-white ring-1 ring-black/10 hover:ring-black/30'}`}>
                {c.name}
              </button>
            ))}
          </div>
        )}>
        Every rule replayed on the same full test week: the dispatcher plans with travel times from the weeks before, and what happens uses every trip of the test week.
      </PageHeader>

      {res.error ? (
        res.error.status === 404 ? (
          <EmptyState icon={BarChart3} title="No offline results for this city yet"
            action={<button type="button" onClick={res.reload} className="rounded-full bg-neutral-950 px-5 py-2.5 text-[14px] font-semibold text-white">Try again</button>}>
            {res.error.message} Run the offline experiments for this city (fairfare.experiments), then reload.
          </EmptyState>
        ) : <ErrorBox error={res.error} onRetry={res.reload} title="Could not load the results" />
      ) : !d ? (
        <div className="space-y-4"><div className="grid gap-4 lg:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-80" rounded="rounded-3xl" />)}</div><Skeleton className="h-96" rounded="rounded-3xl" /></div>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center gap-3 text-[12.5px] text-neutral-500">
            {FAMILY_ORDER.map((f) => (
              <span key={f} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: familyColor(f) }} />{FAMILIES[f].name}</span>
            ))}
            {d.created && <span className="ml-auto tabular">computed {d.created.replace('T', ' ').slice(0, 16)}</span>}
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="!p-5">
              <h3 className="text-[15px] font-bold tracking-tight">Value per hour, PT ÷ FT (thesis measure)</h3>
              <p className="mb-4 text-[12.5px] text-neutral-500">Part-time drivers' average value per hour divided by full-time drivers'. 1.00 = equal.</p>
              <BarChart rows={bars('rate_ratio')} refValue={1} refLabel="1.00 = equal" format={fmtRatio} />
            </Card>
            <Card className="!p-5">
              <h3 className="text-[15px] font-bold tracking-tight">Between-group variance of value per hour</h3>
              <p className="mb-4 text-[12.5px] text-neutral-500">How far the full-time and part-time averages of value per hour sit from the fleet average. Lower = closer.</p>
              <BarChart rows={bars('rate_between')} format={fmtSig} />
            </Card>
            <Card className="!p-5">
              <h3 className="text-[15px] font-bold tracking-tight">Total value</h3>
              <p className="mb-4 text-[12.5px] text-neutral-500">What the week's trips were worth minus the empty drives to the pickups (not pay). Higher = more efficient.</p>
              <BarChart rows={bars('total_value')} format={(v) => fmtMoneyCompact(v, currency)} />
            </Card>
          </div>

          <Card className="!p-0 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[980px] text-left text-[13.5px]">
                <thead className="bg-neutral-50 text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
                  <tr>
                    <th className="px-5 py-3">Rule</th>
                    {COLS.map((c) => <th key={c.key} title={c.title} className="px-3 py-3 text-right">{c.label}</th>)}
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-100">
                  {rows.map((r) => (
                    <tr key={r.algorithm} className={r.family === 'yours' ? 'bg-accent-50/70' : ''}>
                      <td className="px-5 py-2.5">
                        <span className="flex items-center gap-2">
                          <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: familyColor(r.family) }} />
                          <span className={r.family === 'yours' ? 'font-bold' : 'font-medium'}>{r.name}</span>
                        </span>
                      </td>
                      {COLS.map((c) => {
                        const best = bestOf(rows, c);
                        const isBest = best != null && r[c.key] === best;
                        return (
                          <td key={c.key} className={`px-3 py-2.5 text-right tabular ${isBest ? 'font-bold text-accent-600' : ''}`}>{c.fmt(r[c.key], currency)}</td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="border-t border-neutral-100 px-5 py-3 text-[12px] leading-relaxed text-neutral-500">
              Value/h = value per hour, the thesis measure the rules balance (what a trip is worth minus the empty drive to the pickup).
              {' '}Pay/h = take-home pay per hour (the drivers' share of the fares). PT ÷ FT divides the part-time average by the full-time average; 1.00 = equal.
              {' '}Green marks the best number in each column. Money in {currency}; per-hour figures count drivers with at least 2 hours online.
            </div>
          </Card>

          {d.notes?.length > 0 && (
            <Card className="!p-5">
              <div className="mb-2 flex items-center gap-2 text-[14px] font-bold"><Info size={16} /> Notes</div>
              <ul className="list-disc space-y-1 pl-5 text-[13.5px] leading-relaxed text-neutral-600">
                {d.notes.map((n) => <li key={n}>{n}</li>)}
              </ul>
            </Card>
          )}

          {d.research_reference && (
            <Card className="!p-6">
              <div className="flex items-center gap-2 text-[12px] font-semibold uppercase tracking-[0.12em] text-neutral-500"><BookMarked size={15} /> Research reference</div>
              <h3 className="mt-1 text-[20px] font-bold tracking-tight">The thesis's own numbers ({d.research_reference.unit || 'distance units'})</h3>
              <p className="mt-1 mb-4 max-w-3xl text-[13.5px] leading-relaxed text-neutral-600">
                From {d.research_reference.source}. These results measure value in distance units, not money, so compare their direction with the table above, not their size.
              </p>
              <ReferenceTable rows={d.research_reference.rows} />
            </Card>
          )}
        </div>
      )}
    </SiteLayout>
  );
}
