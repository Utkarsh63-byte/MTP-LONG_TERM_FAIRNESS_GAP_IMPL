import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight, ArrowUpRight, BarChart3, BookOpen, Check, ChevronDown, Clock4, Database, MonitorPlay,
  CarFront, Scale, Smartphone, Users,
} from 'lucide-react';
import { useAsync, useBackend, useHref, useSession, useStoreApi } from '../api/backend';
import { SiteLayout, Card } from '../components/SiteLayout';
import { Wordmark } from '../components/Wordmark';
import { ErrorBox } from '../components/ErrorBox';
import { Skeleton, Spinner } from '../components/Skeleton';
import { FAMILIES, familyColor, fmtLocalClock, fmtPct, fmtRatio, sessionDataDay } from '../lib/format';
import { FAMILY_ORDER } from '../api/contract';

function Step({ n, title, children, right }) {
  return (
    <div className="mb-4 flex items-end justify-between gap-4">
      <div className="flex items-center gap-3">
        <span className="grid h-7 w-7 place-items-center rounded-full bg-neutral-950 text-[13px] font-bold text-white">{n}</span>
        <h2 className="text-[20px] font-bold tracking-tight">{title}</h2>
        {children}
      </div>
      {right}
    </div>
  );
}

function CityCard({ city, selected, onSelect }) {
  const real = city.kind === 'real';
  return (
    <button
      type="button"
      data-testid={`city-${city.id}`}
      onClick={onSelect}
      aria-pressed={selected}
      className={`group relative flex flex-col rounded-3xl bg-white p-5 text-left transition-all duration-200 ${selected ? 'shadow-[0_12px_40px_-16px_rgba(0,0,0,0.35)] ring-2 ring-neutral-950' : 'shadow-sm ring-1 ring-black/[0.06] hover:-translate-y-0.5 hover:shadow-md'}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[22px] font-bold leading-tight tracking-tight">{city.name}</div>
          <div className="text-[13px] text-neutral-500">{city.country}</div>
        </div>
        <span className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${real ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200' : 'bg-violet-50 text-violet-700 ring-1 ring-violet-200'}`}>
          {real ? 'Real data' : 'Synthetic'}
        </span>
      </div>
      <p className="mt-3 line-clamp-2 text-[13px] leading-snug text-neutral-600">{city.description}</p>
      <div className="mt-4 flex items-center gap-4 text-[13px] font-medium text-neutral-700">
        <span className="inline-flex items-center gap-1.5"><Users size={14} className="text-neutral-400" />{city.n_drivers} drivers</span>
        <span className="inline-flex items-center gap-1.5"><Database size={14} className="text-neutral-400" />{city.n_nodes} zones</span>
        {!city.trained && <span className="text-[12px] text-amber-700">models not trained</span>}
      </div>
      <span className={`absolute bottom-4 right-4 grid h-6 w-6 place-items-center rounded-full bg-neutral-950 text-white transition-all duration-200 ${selected ? 'scale-100 opacity-100' : 'scale-50 opacity-0'}`}>
        <Check size={14} strokeWidth={3} />
      </span>
    </button>
  );
}

/** One rule in the chooser: a radio with the rule's name and its thesis gaps. */
function RuleRow({ a, selected, onSelect }) {
  const disabled = a.available === false || a.trained === false;
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      disabled={disabled}
      onClick={onSelect}
      className={`group flex w-full items-center gap-3 rounded-2xl px-3 py-2.5 text-left transition-colors duration-150 ${selected ? 'bg-neutral-950 text-white shadow-[0_10px_24px_-14px_rgba(0,0,0,0.7)]' : 'hover:bg-black/[0.035]'} ${disabled ? 'cursor-not-allowed opacity-45' : ''}`}
    >
      <span className={`grid h-[18px] w-[18px] shrink-0 place-items-center rounded-full transition-colors ${selected ? 'bg-accent' : 'ring-2 ring-inset ring-neutral-300 group-hover:ring-neutral-400'}`}>
        {selected && <Check size={11} strokeWidth={4} className="text-white" />}
      </span>
      <span className="min-w-0 flex-1 text-[14.5px] font-semibold leading-snug tracking-tight">{a.name}</span>
      {disabled ? (
        <span className="shrink-0 rounded-md bg-amber-50 px-1.5 py-0.5 text-[10.5px] font-semibold text-amber-700">not trained here</span>
      ) : a.gaps?.length > 0 && (
        <span className={`shrink-0 rounded-md px-1.5 py-0.5 text-[10.5px] font-semibold tabular ${selected ? 'bg-white/15 text-white' : 'bg-accent-50 text-accent-600'}`}>
          Gaps {a.gaps.join(' · ')}
        </span>
      )}
    </button>
  );
}

function Fact({ label, children }) {
  return (
    <div className="rounded-2xl bg-neutral-50 px-4 py-3 ring-1 ring-black/[0.04]">
      <dt className="text-[11px] font-bold uppercase tracking-[0.1em] text-neutral-500">{label}</dt>
      <dd className="mt-1 text-[14px] font-medium leading-snug text-neutral-900">{children}</dd>
    </div>
  );
}

function Stat({ label, value, sub }) {
  return (
    <div className="min-w-0">
      <div className="text-[22px] font-bold leading-none tracking-tight tabular">{value}</div>
      <div className="mt-1.5 text-[12px] font-medium leading-snug text-neutral-600">{label}</div>
      {sub && <div className="text-[11.5px] leading-snug text-neutral-400">{sub}</div>}
    </div>
  );
}

/** The chosen rule: what it does, what it calls fair, and what it did in the city's offline week. */
function RuleDetail({ a, city, results, href }) {
  const rows = results?.rows ?? [];
  const row = rows.find((r) => r.algorithm === a.id) ?? null;
  const best = rows.reduce((m, r) => (Number.isFinite(r.total_value) && r.total_value > m ? r.total_value : m), -Infinity);
  return (
    <section data-testid="rule-detail" aria-live="polite" className="rounded-3xl bg-white p-6 shadow-sm ring-1 ring-black/[0.06] lg:sticky lg:top-6">
      <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-[0.12em] text-neutral-500">
        <span className="h-2.5 w-2.5 rounded-full" style={{ background: familyColor(a.family) }} />
        {FAMILIES[a.family]?.name ?? a.family}
      </div>
      <h3 className="mt-2 text-[24px] font-extrabold leading-tight tracking-tight">{a.name}</h3>
      <p className="mt-2 text-[15px] leading-relaxed text-neutral-600">{a.short}</p>
      {(a.gaps?.length > 0 || a.model) && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {a.gaps?.map((g) => (
            <span key={g} className="rounded-md bg-accent-50 px-2 py-0.5 text-[11.5px] font-semibold text-accent-600">Gap {g}</span>
          ))}
          {a.model && <span className="rounded-md bg-neutral-100 px-2 py-0.5 text-[11.5px] font-semibold text-neutral-600">Learned value table</span>}
        </div>
      )}
      <dl className="mt-5 grid gap-2.5 sm:grid-cols-2">
        {a.fair_means && <Fact label="Fair means">{a.fair_means}</Fact>}
        {a.matching && <Fact label="Matching">{a.matching}</Fact>}
      </dl>
      {row && city && (
        <div className="mt-5 border-t border-black/[0.06] pt-4">
          <div className="text-[12.5px] font-semibold text-neutral-500">Offline test week in {city.name}</div>
          <div className="mt-3 grid grid-cols-3 gap-4">
            <Stat label="Value per hour, part-time ÷ full-time" value={fmtRatio(row.rate_ratio)} sub="1.00 = equal" />
            <Stat label="Total value" value={best > 0 ? fmtPct(row.total_value / best) : '–'} sub="of the best rule here" />
            <Stat label="Requests served" value={fmtPct(row.service_rate)} />
          </div>
        </div>
      )}
      <div className="mt-5 flex flex-wrap gap-x-5 gap-y-2 text-[13.5px] font-semibold">
        <Link to={href(`/learn#algo-${a.id}`)} className="inline-flex items-center gap-1 text-neutral-900 underline decoration-neutral-300 underline-offset-4 hover:decoration-neutral-900">
          How it decides <ArrowRight size={14} />
        </Link>
        {city && (
          <Link to={href(`/results?city=${city.id}`)} className="inline-flex items-center gap-1 text-neutral-600 underline decoration-neutral-300 underline-offset-4 hover:text-neutral-900 hover:decoration-neutral-900">
            Every rule in {city.name} <ArrowRight size={14} />
          </Link>
        )}
      </div>
    </section>
  );
}

function LaunchCard({ to, testId, icon: Icon, title, text, accent }) {
  return (
    <a
      href={to}
      target="_blank"
      rel="noopener noreferrer"
      data-testid={testId}
      className="group relative flex flex-col overflow-hidden rounded-3xl bg-neutral-950 p-6 text-white shadow-[0_20px_50px_-24px_rgba(0,0,0,0.6)] transition-transform duration-200 hover:-translate-y-1"
    >
      <span className="absolute -right-10 -top-10 h-36 w-36 rounded-full opacity-25 blur-2xl transition-opacity group-hover:opacity-40" style={{ background: accent }} />
      <span className="grid h-12 w-12 place-items-center rounded-2xl bg-white/10"><Icon size={24} /></span>
      <span className="mt-6 flex items-center gap-2 text-[22px] font-bold tracking-tight">
        {title}
        <ArrowUpRight size={20} className="opacity-60 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
      </span>
      <span className="mt-1 text-[14px] leading-snug text-white/65">{text}</span>
    </a>
  );
}

/** "Started at Bengaluru's local time (Fri 18:00) · replaying Fri 1 Mar 2024 · speed 10×". */
function startLine(session) {
  const speed = `speed ${session.speed}×`;
  if (!session.local_start) return `Simulated clock ${session.clock} · ${speed}`;
  return `Started at ${session.city_name}'s local time (${fmtLocalClock(session.local_start)}) · replaying ${sessionDataDay(session)} · ${speed}`;
}

export default function Home() {
  const backend = useBackend();
  const store = useStoreApi();
  const href = useHref();
  const { session, error: sessionError, retry } = useSession();
  const cities = useAsync(() => backend.cities(), [backend]);
  const [city, setCity] = useState(null);
  const [algo, setAlgo] = useState(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState(null);
  const [started, setStarted] = useState(false);

  useEffect(() => {
    if (city || !cities.data?.length) return;
    const fromSession = session && cities.data.find((c) => c.id === session.city);
    setCity((fromSession || cities.data[0]).id);
  }, [cities.data, session, city]);
  useEffect(() => {
    if (!algo && session?.algorithm) setAlgo(session.algorithm);
  }, [session, algo]);

  const algos = useAsync(() => (city ? backend.algorithms(city) : Promise.resolve(null)), [backend, city]);
  // the city's offline week, for the chosen rule's numbers (none yet: the card just leaves them out)
  const results = useAsync(() => (city ? backend.results(city).catch(() => null) : Promise.resolve(null)), [backend, city]);
  const selectedCity = cities.data?.find((c) => c.id === city) ?? null;
  const grouped = useMemo(() => {
    const out = {};
    for (const a of algos.data ?? []) (out[a.family] ||= []).push(a);
    return out;
  }, [algos.data]);
  // the server's default rule: FairFare + riders where the city has it, else FairFare
  const fallback = (algos.data ?? []).find((a) => a.id === 'ours_riders' && a.trained !== false)?.id ?? 'ours';
  const algoId = algo ?? fallback;
  const chosen = algos.data?.find((a) => a.id === algoId) ?? algos.data?.find((a) => a.id === fallback) ?? algos.data?.[0] ?? null;

  const start = async () => {
    setStarting(true);
    setStartError(null);
    try {
      const s = await backend.startSession({ city, algorithm: algoId });
      store.dispatch({ type: 'session', session: s });
      setStarted(true);
    } catch (e) {
      setStartError(e);
    } finally {
      setStarting(false);
    }
  };

  const loading = Boolean(session?.loading);
  const matches = session && session.city === city && session.algorithm === algoId;
  const ready = session && !loading;

  return (
    <SiteLayout>
      {/* hero */}
      <section className="relative pb-14 pt-16 sm:pt-20">
        <div className="pointer-events-none absolute -top-10 right-0 hidden h-[340px] w-[340px] rounded-full bg-accent/10 blur-3xl md:block" />
        <div className="relative animate-fade-in">
          <Wordmark size="xl" className="max-sm:scale-75 max-sm:origin-left" />
          <h1 className="mt-6 text-[52px] font-extrabold leading-[0.98] tracking-[-0.045em] sm:text-[76px]">Every hour counts</h1>
          <p className="mt-5 max-w-2xl text-[19px] leading-relaxed text-neutral-600">
            A live ride-hailing city whose dispatcher evens out what drivers make <strong className="font-semibold text-neutral-950">per hour online</strong>, not just their weekly totals.
            Request a ride, drive as Ramesh, Suresh, Mohan or any other driver, and watch each decision and fairness number update as it happens.
          </p>
        </div>
      </section>

      {/* 1. city */}
      <section className="mb-12">
        <Step n={1} title="Choose a city" />
        {cities.error ? (
          <ErrorBox error={cities.error} onRetry={cities.reload} title="Could not load the cities" />
        ) : cities.loading && !cities.data ? (
          <div className="grid gap-4 md:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-44" rounded="rounded-3xl" />)}</div>
        ) : cities.data?.length === 0 ? (
          <ErrorBox error="No city bundle is built yet. Build one with `python -m fairfare.cities build <city>`." title="No cities" />
        ) : (
          <div className="grid gap-4 md:grid-cols-3">
            {cities.data.map((c) => <CityCard key={c.id} city={c} selected={c.id === city} onSelect={() => { setCity(c.id); setStarted(false); }} />)}
          </div>
        )}
        {selectedCity && (
          <details className="group mt-4 rounded-2xl bg-white/70 px-5 py-3.5 ring-1 ring-black/[0.05] open:bg-white">
            <summary className="flex cursor-pointer list-none items-center justify-between text-[14px] font-semibold">
              <span>About this data · {selectedCity.name}</span>
              <ChevronDown size={16} className="text-neutral-400 transition-transform group-open:rotate-180" />
            </summary>
            <div className="mt-3 text-[13.5px] leading-relaxed text-neutral-600">
              <p>
                <span className="font-medium text-neutral-800">Source:</span>{' '}
                {selectedCity.source_url ? <a className="underline decoration-neutral-300 underline-offset-2 hover:decoration-neutral-800" href={selectedCity.source_url} target="_blank" rel="noreferrer">{selectedCity.source}</a> : selectedCity.source}
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {selectedCity.limitations.map((l) => <li key={l}>{l}</li>)}
              </ul>
            </div>
          </details>
        )}
      </section>

      {/* 2. algorithm */}
      <section className="mb-12">
        <Step n={2} title="Choose the dispatch rule" />
        <p className="-mt-1 mb-4 max-w-2xl text-[14.5px] leading-relaxed text-neutral-600">
          The rule decides which free driver gets each ride. Pick one to see what it calls fair and what it did in this city&apos;s offline week.
        </p>
        {algos.error ? (
          <ErrorBox error={algos.error} onRetry={algos.reload} title="Could not load the rules" />
        ) : !algos.data ? (
          <div className="grid gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <Skeleton className="h-[560px]" rounded="rounded-3xl" />
            <Skeleton className="h-80" rounded="rounded-3xl" />
          </div>
        ) : (
          <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <div role="radiogroup" aria-label="Dispatch rule" className="rounded-3xl bg-white p-2 shadow-sm ring-1 ring-black/[0.06]">
              {FAMILY_ORDER.filter((f) => grouped[f]?.length).map((f, i) => (
                <div key={f} className={i ? 'mt-1 border-t border-black/[0.05] pt-1' : ''}>
                  <div className="flex items-center gap-2 px-3 pb-1 pt-2.5">
                    <span className="h-2 w-2 rounded-full" style={{ background: familyColor(f) }} />
                    <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-neutral-500">{FAMILIES[f]?.name ?? f}</span>
                  </div>
                  {grouped[f].map((a) => (
                    <RuleRow key={a.id} a={a} selected={a.id === chosen?.id} onSelect={() => { setAlgo(a.id); setStarted(false); }} />
                  ))}
                </div>
              ))}
            </div>
            {chosen && <RuleDetail a={chosen} city={selectedCity} results={results.data} href={href} />}
          </div>
        )}
      </section>

      {/* 3. start and open the tabs */}
      <section className="mb-14">
        <Step n={3} title="Start and open the three tabs" />
        <Card className="!p-7">
          <div className="flex flex-col gap-5 md:flex-row md:items-center md:justify-between">
            <div className="min-w-0">
              {sessionError && !session ? (
                <ErrorBox error={sessionError} onRetry={retry} title="The live session is not available" />
              ) : session ? (
                <div>
                  <div className="flex items-center gap-2 text-[13px] font-semibold">
                    <span className={`h-2 w-2 rounded-full ${loading ? 'animate-blink bg-amber-500' : 'bg-accent'}`} />
                    {loading ? 'Building the session…' : 'Live now'}
                  </div>
                  <div className="mt-1 text-[18px] font-bold tracking-tight">
                    {session.city_name} · {session.algorithm_name}
                  </div>
                  <div className="text-[13px] text-neutral-500 tabular">{startLine(session)}</div>
                </div>
              ) : (
                <Skeleton className="h-12 w-72" />
              )}
            </div>
            <button
              type="button"
              onClick={start}
              disabled={!city || starting || loading}
              className="inline-flex h-14 shrink-0 items-center justify-center gap-2.5 rounded-2xl bg-neutral-950 px-7 text-[16px] font-semibold text-white shadow-[0_12px_30px_-12px_rgba(0,0,0,0.6)] transition hover:bg-neutral-800 active:scale-[0.98] disabled:opacity-50"
            >
              {starting || loading ? <Spinner size={18} /> : <MonitorPlay size={19} />}
              {starting || loading ? 'Starting…' : matches && ready ? 'Restart live demo' : 'Start live demo'}
              {!starting && !loading && <ArrowRight size={18} />}
            </button>
          </div>
          <p className="mt-4 flex items-start gap-2 text-[13px] leading-relaxed text-neutral-500">
            <Clock4 size={15} className="mt-0.5 shrink-0 text-neutral-400" />
            <span>
              Each session starts at the city&apos;s local time right now, on the same weekday in the city&apos;s trip data,
              with the five days before it already played. Restart begins again from the new local time.
            </span>
          </p>
          {startError && <ErrorBox className="mt-4" error={startError} onRetry={start} title="Could not start the session" />}
          {ready && (
            <div className={`mt-7 grid gap-4 md:grid-cols-3 ${started ? 'animate-fade-in' : ''}`}>
              <LaunchCard to={href('/rider')} testId="open-rider" icon={Smartphone} title="Rider" text="Request a ride and see why this driver was chosen." accent="#10B981" />
              <LaunchCard to={href('/driver')} testId="open-driver" icon={CarFront} title="Driver" text="Drive as Ramesh, Suresh, Mohan or any other driver. Offers wait for your Accept." accent="#3B82F6" />
              <LaunchCard to={href('/control')} testId="open-control" icon={MonitorPlay} title="Control room" text="Every car and every decision, with the per-hour value and pay ratios as they change." accent="#F97316" />
            </div>
          )}
          {ready && (
            <p className="mt-4 text-[12.5px] text-neutral-500">
              Tip: put the three tabs side by side. An offer to a driver open in a Driver tab waits
              {Number.isFinite(session.offer_timeout_s) ? ` ${session.offer_timeout_s} seconds` : ''} for Accept or Decline.
            </p>
          )}
        </Card>
      </section>

      {/* explore */}
      <section>
        <h2 className="mb-4 text-[20px] font-bold tracking-tight">Explore the results</h2>
        <div className="grid gap-4 md:grid-cols-3">
          {[
            { to: '/compare', icon: Scale, title: 'Compare', text: 'Two rules side by side over a full week.' },
            { to: '/learn', icon: BookOpen, title: 'Learn', text: 'How every rule decides, with a worked example.' },
            { to: '/results', icon: BarChart3, title: 'Results', text: 'All rules, all cities, in one table.' },
          ].map((l) => (
            <Link key={l.to} to={href(l.to)} className="group flex items-center gap-4 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-black/[0.05] transition hover:-translate-y-0.5 hover:shadow-md">
              <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-neutral-100"><l.icon size={20} /></span>
              <span className="min-w-0 flex-1">
                <span className="block text-[16px] font-bold tracking-tight">{l.title}</span>
                <span className="block text-[13px] text-neutral-500">{l.text}</span>
              </span>
              <ArrowRight size={18} className="text-neutral-400 transition-transform group-hover:translate-x-0.5" />
            </Link>
          ))}
        </div>
      </section>
    </SiteLayout>
  );
}
