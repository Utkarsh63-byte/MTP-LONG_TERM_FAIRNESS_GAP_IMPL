import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { BookOpen, Check, Minus, Quote } from 'lucide-react';
import { useAsync, useBackend } from '../api/backend';
import { SiteLayout, PageHeader, Card, EmptyState } from '../components/SiteLayout';
import { ErrorBox } from '../components/ErrorBox';
import { Skeleton } from '../components/Skeleton';
import { DataTable, cellText, headerLabel } from '../components/DataTable';
import { FAMILIES, familyColor, fmtRatio, groupColor } from '../lib/format';
import { FAMILY_ORDER } from '../api/contract';

const asList = (x) => (Array.isArray(x) ? x : x ? String(x).split(/;\s+|\n+/).filter(Boolean) : []);

function Formula({ children, className = '' }) {
  if (!children) return null;
  return (
    <pre className={`overflow-x-auto whitespace-pre-wrap rounded-2xl bg-neutral-950 px-4 py-3 font-mono text-[13px] leading-relaxed text-emerald-200 ${className}`}>{children}</pre>
  );
}

function FamilyBadge({ family }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-neutral-100 px-2.5 py-1 text-[11px] font-semibold text-neutral-700">
      <span className="h-2 w-2 rounded-full" style={{ background: familyColor(family) }} />
      {FAMILIES[family]?.short ?? family}
    </span>
  );
}

/** Any plain object: arrays of objects become tables, lists of text bullets, other values chips. */
function Generic({ obj, skip = [] }) {
  const entries = Object.entries(obj || {}).filter(([k]) => !skip.includes(k));
  const scalars = entries.filter(([, v]) => v == null || typeof v !== 'object');
  const tables = entries.filter(([, v]) => Array.isArray(v) && v.length && v[0] && typeof v[0] === 'object');
  const lists = entries.filter(([, v]) => Array.isArray(v) && v.length && typeof v[0] !== 'object');
  const objects = entries.filter(([, v]) => v && typeof v === 'object' && !Array.isArray(v));
  return (
    <div className="space-y-4">
      {scalars.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {scalars.map(([k, v]) => (
            <span key={k} className="rounded-full bg-neutral-100 px-3 py-1 text-[12.5px]">
              <span className="text-neutral-500">{headerLabel(k)}</span> <span className="font-semibold tabular">{cellText(k, v)}</span>
            </span>
          ))}
        </div>
      )}
      {objects.map(([k, v]) => (
        <div key={k} className="text-[13.5px] leading-relaxed">
          <span className="font-semibold">{headerLabel(k)}: </span>
          <span className="text-neutral-600 tabular">{Object.entries(v).map(([kk, vv]) => `${headerLabel(kk)} ${cellText(kk, vv)}`).join(' · ')}</span>
        </div>
      ))}
      {tables.map(([k, v]) => (
        <div key={k}>
          <div className="mb-1.5 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">{headerLabel(k)}</div>
          <DataTable rows={v} dense />
        </div>
      ))}
      {lists.map(([k, v]) => (
        <ul key={k} className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-neutral-500">
          {v.map((x) => <li key={String(x)}>{String(x)}</li>)}
        </ul>
      ))}
    </div>
  );
}

// the facts worth showing per driver, in this order, under any of these names
const DRIVER_FACTS = [
  ['hours_week', 'hours'], ['earned_week', 'earnings', 'earned'], ['rate'], ['busy_share'],
  ['idle_hours'], ['trips'], ['pickup_km'],
];

function driverFacts(d) {
  const out = [];
  for (const names of DRIVER_FACTS) {
    const k = names.find((n) => d[n] != null && typeof d[n] !== 'object');
    if (k) out.push([k, d[k]]);
  }
  if (out.length) return out;
  return Object.entries(d).filter(([k, v]) => !['name', 'group', 'group_name', 'id', 'key'].includes(k) && typeof v !== 'object');
}

// the thesis's money per driver is value (trip worth minus empty drives), not take-home pay
const FACT_LABEL = {
  hours: 'Hours this week', hours_week: 'Hours this week', earned_week: 'Value this week', earnings: 'Value this week',
  earned: 'Value this week', rate: 'Value per hour', idle_hours: 'Idle hours',
};

function Situation({ s }) {
  if (!s) return null;
  const drivers = Array.isArray(s.drivers) ? s.drivers : Array.isArray(s.candidates) ? s.candidates : null;
  const req = s.request;
  const km = req?.km ?? req?.trip_km;
  const fleet = s.fleet && typeof s.fleet === 'object' ? s.fleet : null;
  return (
    <Card className="!p-7">
      <div className="text-[12px] font-semibold uppercase tracking-[0.14em] text-accent-600">The situation</div>
      <h2 className="mt-1 text-[28px] font-extrabold tracking-tight">{s.title ?? 'One request, three drivers'}</h2>
      {s.text && <p className="mt-2 max-w-3xl text-[16px] leading-relaxed text-neutral-600">{s.text}</p>}
      {req && typeof req === 'object' && (
        <div className="mt-4 inline-flex flex-wrap items-center gap-2 rounded-2xl bg-neutral-100 px-4 py-2.5 text-[14px]">
          <span className="h-2.5 w-2.5 rounded-full bg-neutral-950" />
          <span className="font-semibold">{req.from ?? req.pickup}</span>
          <span className="text-neutral-400">→</span>
          <span className="h-2.5 w-2.5 bg-neutral-950" />
          <span className="font-semibold">{req.to ?? req.dropoff}</span>
          {km != null && <span className="text-neutral-500">· {cellText('km', km)} km</span>}
          {req.congestion != null && <span className="text-neutral-500">· congestion ×{cellText('congestion', req.congestion)}</span>}
          {(s.clock || s.time) && <span className="text-neutral-500">· {s.clock ?? s.time}</span>}
        </div>
      )}
      {drivers && (
        <div className="mt-5 grid gap-3 md:grid-cols-3">
          {drivers.map((d) => (
            <div key={d.name} className="rounded-2xl bg-neutral-50 p-4 ring-1 ring-black/[0.05]">
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full" style={{ background: groupColor(d.group) }} />
                <span className="text-[17px] font-bold tracking-tight">{d.name}</span>
                <span className="text-[12px] text-neutral-500">{d.group_name ? cellText('group_name', d.group_name) : cellText('group', d.group)}</span>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-y-1.5 text-[13px]">
                {driverFacts(d).map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="text-neutral-500">{FACT_LABEL[k] ?? headerLabel(k)}</dt>
                    <dd className="text-right font-semibold tabular">{cellText(k, v)}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </div>
      )}
      {fleet && (
        <div className="mt-4 flex flex-wrap gap-2">
          {[['n_drivers', 'Fleet'], ['rate_ft', 'Full-time value per hour'], ['rate_pt', 'Part-time value per hour'], ['rate_ratio', 'Value per hour, PT ÷ FT']]
            .filter(([k]) => fleet[k] != null)
            .map(([k, label]) => (
              <span key={k} className="rounded-full bg-neutral-100 px-3 py-1 text-[12.5px]">
                <span className="text-neutral-500">{label}</span>{' '}
                <span className="font-semibold tabular">{k === 'rate_ratio' ? fmtRatio(fleet[k]) : k === 'n_drivers' ? `${fleet[k]} drivers` : cellText(k, fleet[k])}</span>
              </span>
            ))}
        </div>
      )}
      {Array.isArray(s.notes) && s.notes.length > 0 && (
        <ul className="mt-4 list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-neutral-500">
          {s.notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      )}
      {s.weights && typeof s.weights === 'object' && (
        <details className="mt-4 text-[13px] text-neutral-600">
          <summary className="cursor-pointer font-semibold text-neutral-800">Model weights</summary>
          <div className="mt-2 tabular">{Object.entries(s.weights).map(([k, v]) => `${k} ${cellText(k, v)}`).join(' · ')}</div>
        </details>
      )}
    </Card>
  );
}

function AlgorithmCard({ a, candidates }) {
  return (
    <Card as="article" id={`algo-${a.id}`} className={`scroll-mt-24 !p-7 ${a.family === 'yours' ? 'ring-2 ring-accent/50' : ''}`}>
      <div className="flex flex-wrap items-center gap-2">
        <FamilyBadge family={a.family} />
        {Array.isArray(a.gaps) && a.gaps.map((g) => (
          <span key={g} className="rounded-md bg-accent-50 px-1.5 py-0.5 text-[11px] font-semibold text-accent-600">Gap {g}</span>
        ))}
        {a.paper && <span className="text-[12px] text-neutral-500">{a.paper}</span>}
      </div>
      <h3 className="mt-2 text-[24px] font-extrabold tracking-tight">{a.name}</h3>
      <p className="mt-2 max-w-3xl text-[15.5px] leading-relaxed text-neutral-700">{a.how}</p>
      <Formula className="mt-4">{a.formula}</Formula>
      <div className="mt-5 grid gap-4 md:grid-cols-2">
        <div>
          <div className="mb-1.5 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Strengths</div>
          <ul className="space-y-1.5 text-[14px]">
            {asList(a.strengths).map((s) => <li key={s} className="flex gap-2"><Check size={16} className="mt-0.5 shrink-0 text-accent-600" />{s}</li>)}
          </ul>
        </div>
        <div>
          <div className="mb-1.5 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Weaknesses</div>
          <ul className="space-y-1.5 text-[14px]">
            {asList(a.weaknesses).map((s) => <li key={s} className="flex gap-2"><Minus size={16} className="mt-0.5 shrink-0 text-rose-500" />{s}</li>)}
          </ul>
        </div>
      </div>
      {a.steps?.length > 0 && (
        <div className="mt-6">
          <div className="mb-3 text-[12px] font-semibold uppercase tracking-wider text-neutral-500">Worked example</div>
          <ol className="space-y-4">
            {a.steps.map((st, i) => (
              <li key={`${st.title}-${i}`} className="relative pl-9">
                <span className="absolute left-0 top-0 grid h-6 w-6 place-items-center rounded-full bg-neutral-950 text-[12px] font-bold text-white">{i + 1}</span>
                <div className="text-[15px] font-semibold">{st.title}</div>
                {st.text && <p className="mt-0.5 text-[14px] text-neutral-600">{st.text}</p>}
                {st.rows?.length > 0 && (
                  <div className="mt-2">
                    <DataTable rows={st.rows} dense highlight={(r) => (r.driver ?? r.name) === a.choice_name || r.driver_id === a.choice || r.id === a.choice} />
                  </div>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
      <div className="mt-6 flex gap-3 rounded-2xl bg-accent-50 px-4 py-3.5 ring-1 ring-accent/20">
        <Quote size={18} className="mt-0.5 shrink-0 text-accent-600" />
        <div>
          <div className="text-[13px] font-semibold text-accent-600">Chooses {a.choice_name ?? candidates?.[a.choice] ?? a.choice}</div>
          <p className="text-[14.5px] leading-relaxed text-neutral-800">{a.verdict}</p>
        </div>
      </div>
    </Card>
  );
}

export default function Learn() {
  const backend = useBackend();
  const learn = useAsync(() => backend.learn(), [backend]);
  const d = learn.data;
  // /learn#algo-ours (the Rider quote's info button): the guide loads first, then scroll to that rule
  const { hash } = useLocation();
  useEffect(() => {
    if (!d || !hash) return;
    document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView({ block: 'start' });
  }, [d, hash]);
  const byFamily = {};
  for (const a of d?.algorithms ?? []) (byFamily[a.family] ||= []).push(a);
  const ordered = FAMILY_ORDER.flatMap((f) => byFamily[f] ?? []).concat((d?.algorithms ?? []).filter((a) => !FAMILY_ORDER.includes(a.family)));

  return (
    <SiteLayout>
      <PageHeader eyebrow="Algorithm guide" title="Learn">
        How every dispatch rule decides, one Friday evening, with the numbers worked out. Read it top to bottom before the viva.
      </PageHeader>

      {learn.error ? (
        learn.error.status === 503 || learn.error.status === 404
          ? <EmptyState icon={BookOpen} title="The guide is not ready yet">{learn.error.message}</EmptyState>
          : <ErrorBox error={learn.error} onRetry={learn.reload} title="Could not load the guide" />
      ) : !d ? (
        <div className="space-y-4"><Skeleton className="h-64" rounded="rounded-3xl" /><Skeleton className="h-40" rounded="rounded-3xl" /><Skeleton className="h-96" rounded="rounded-3xl" /></div>
      ) : (
        <div className="space-y-12">
          <Situation s={d.situation} />

          <section>
            <h2 className="mb-1 text-[26px] font-extrabold tracking-tight">Ideas you need</h2>
            <p className="mb-5 text-[15px] text-neutral-500">The building blocks every rule below combines differently.</p>
            <div className="grid gap-4 md:grid-cols-2">
              {d.concepts.map((c) => (
                <Card key={c.id} className="!p-6">
                  <h3 className="text-[17px] font-bold tracking-tight">{c.title}</h3>
                  <p className="mt-1.5 text-[14.5px] leading-relaxed text-neutral-600">{c.text}</p>
                  <Formula className="mt-3 !text-[12.5px]">{c.formula}</Formula>
                </Card>
              ))}
            </div>
          </section>

          <section>
            <h2 className="mb-1 text-[26px] font-extrabold tracking-tight">The rules</h2>
            <p className="mb-4 text-[15px] text-neutral-500">Each rule faces the same request and the same three drivers.</p>
            <nav className="mb-6 flex flex-wrap gap-2" aria-label="Rules">
              {ordered.map((a) => (
                <a key={a.id} href={`#algo-${a.id}`} className="inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1.5 text-[13px] font-medium shadow-sm ring-1 ring-black/[0.06] transition hover:ring-black/20">
                  <span className="h-2 w-2 rounded-full" style={{ background: familyColor(a.family) }} />
                  {a.name.split(' (')[0]}
                  <span className="text-neutral-400">→ {a.choice_name}</span>
                </a>
              ))}
            </nav>
            <div className="space-y-6">
              {ordered.map((a) => <AlgorithmCard key={a.id} a={a} />)}
            </div>
          </section>

          {d.td_demo && (
            <section>
              <h2 className="mb-1 text-[26px] font-extrabold tracking-tight">TD learning, by hand</h2>
              <p className="mb-5 text-[15px] text-neutral-500">How a learned value table moves, one update at a time.</p>
              <Card className="!p-7">
                {d.td_demo.title && <h3 className="text-[19px] font-bold tracking-tight">{d.td_demo.title}</h3>}
                {d.td_demo.text && <p className="mt-1.5 max-w-3xl text-[15px] leading-relaxed text-neutral-600">{d.td_demo.text}</p>}
                <Formula className="my-4">{d.td_demo.formula}</Formula>
                <Generic obj={d.td_demo} skip={['title', 'text', 'formula']} />
              </Card>
            </section>
          )}
        </div>
      )}
    </SiteLayout>
  );
}
