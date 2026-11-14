import { useEffect, useId, useState } from 'react';
import { ChevronDown, Search, UsersRound, X } from 'lucide-react';
import { useBackend } from '../../api/backend';
import { Avatar } from '../../components/Avatar';
import { ErrorBox } from '../../components/ErrorBox';
import { Skeleton } from '../../components/Skeleton';
import { fmtHours, fmtRate, firstName, groupColor, groupName, plural } from '../../lib/format';

/** The list refreshes this often while the sheet is open. */
export const REFRESH_MS = 3000;

export const STATUS_LABEL = { offline: 'Offline', idle: 'Idle', offered: 'Offered', to_pickup: 'To pickup', on_trip: 'On trip' };
const STATUS_STYLE = {
  offline: 'bg-neutral-100 text-neutral-500',
  idle: 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200/70',
  offered: 'bg-amber-50 text-amber-800 ring-1 ring-amber-200',
  to_pickup: 'bg-sky-50 text-sky-800 ring-1 ring-sky-200/70',
  on_trip: 'bg-neutral-950 text-white',
};

export const FILTERS = [
  { id: 'all', label: 'All', test: () => true },
  { id: 'online', label: 'Online', test: (d) => Boolean(d.online) },
  { id: 'ft', label: 'Full-time', test: (d) => d.group === 0 },
  { id: 'pt', label: 'Part-time', test: (d) => d.group === 1 },
  { id: 'mid', label: 'In-between', test: (d) => d.group === 2 },
];

const byName = (a, b) => String(a.name).localeCompare(String(b.name), undefined, { sensitivity: 'base' }) || a.id - b.id;

/** Online drivers first, then by name. */
export function sortDrivers(list) {
  return [...list].sort((a, b) => Number(Boolean(b.online)) - Number(Boolean(a.online)) || byName(a, b));
}

/** The drivers that pass a filter chip and whose name, zone or car contains the query. */
export function filterDrivers(list, { filter = 'all', query = '' } = {}) {
  const f = FILTERS.find((x) => x.id === filter) ?? FILTERS[0];
  const q = query.trim().toLowerCase();
  return list.filter((d) => f.test(d) && (!q || [d.name, d.zone, d.car].some((s) => String(s ?? '').toLowerCase().includes(q))));
}

function Segment({ on, onClick, label, popup = false, expanded = false, children }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={on}
      aria-label={label}
      aria-haspopup={popup ? 'dialog' : undefined}
      aria-expanded={popup ? expanded : undefined}
      onClick={onClick}
      className={`flex h-[30px] min-w-0 items-center justify-center gap-1 rounded-full px-1.5 text-[13px] font-semibold transition-colors ${on ? 'bg-neutral-950 text-white' : 'text-neutral-600 hover:text-neutral-950'}`}
    >
      {children}
    </button>
  );
}

const Dot = ({ group }) => <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ background: groupColor(group) }} />;

/**
 * [Ramesh] [Suresh] [Mohan] [All ▾]: the demo drivers one tap away, and every
 * other driver behind the fourth segment (it shows the chosen driver's first
 * name when that driver is not a demo driver).
 */
export function DriverTabs({ personas, currentId, current, open = false, onPick, onOpenAll }) {
  const other = currentId != null && !personas.some((p) => p.id === currentId);
  const who = other && current?.id === currentId ? current : null;
  return (
    <div
      role="tablist"
      aria-label="Drive as"
      className="pointer-events-auto grid rounded-full bg-white/95 p-1 shadow-[0_8px_24px_-10px_rgba(0,0,0,0.35)] ring-1 ring-black/5 backdrop-blur"
      style={{ gridTemplateColumns: `repeat(${personas.length + 1}, minmax(0, 1fr))` }}
    >
      {personas.map((p) => (
        <Segment key={p.id} on={p.id === currentId} onClick={() => onPick(p.id)}>
          <Dot group={p.group} />
          <span className="truncate">{firstName(p.name)}</span>
        </Segment>
      ))}
      <Segment on={other} popup expanded={open} onClick={onOpenAll}
        label={who ? `${who.name}: choose another driver` : other ? 'Choose another driver' : 'All drivers'}>
        {who ? <Dot group={who.group} /> : <UsersRound size={14} strokeWidth={2.4} className="shrink-0" aria-hidden />}
        <span className="truncate">{who ? firstName(who.name) : other ? '…' : 'All'}</span>
        <ChevronDown size={13} strokeWidth={2.6} className="-mr-0.5 shrink-0 opacity-60" aria-hidden />
      </Segment>
    </div>
  );
}

function StatusPill({ status }) {
  return (
    <span className={`shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ${STATUS_STYLE[status] ?? STATUS_STYLE.offline}`}>
      {STATUS_LABEL[status] ?? status}
    </span>
  );
}

function Badge({ children, tone }) {
  const cls = tone === 'green'
    ? 'bg-accent-50 text-emerald-800 ring-1 ring-emerald-200/70'
    : 'bg-neutral-100 text-neutral-700';
  return <span className={`shrink-0 whitespace-nowrap rounded-md px-1.5 py-px text-[10.5px] font-bold uppercase tracking-wide ${cls}`}>{children}</span>;
}

function DriverRow({ d, current, currency, onSelect }) {
  return (
    <li>
      <button
        type="button"
        data-testid="driver-row"
        aria-current={current ? 'true' : undefined}
        onClick={() => onSelect(d.id)}
        className={`flex w-full items-start gap-3 px-4 py-3 text-left transition-colors ${current ? 'bg-accent-50/80' : 'hover:bg-neutral-50 active:bg-neutral-100'}`}
      >
        <Avatar name={d.name} group={d.group} ring size={40} className="mt-0.5" />
        <span className="min-w-0 flex-1">
          <span className="flex min-w-0 items-center gap-1.5">
            <span data-testid="driver-name" className="truncate text-[15px] font-semibold leading-tight">{d.name}</span>
            <span className="sr-only">{groupName(d.group)}</span>
            {d.persona && <Badge>Demo</Badge>}
            <span className="ml-auto pl-1"><StatusPill status={d.status} /></span>
          </span>
          {/* its own line, so the name is never cut short */}
          {d.manual && (
            <span className="mt-1 flex items-center gap-1.5 text-[11.5px] font-bold uppercase tracking-wide text-emerald-700">
              <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-accent" />Driving now
            </span>
          )}
          <span className="mt-0.5 block truncate text-[12.5px] text-neutral-500">{d.zone} · {d.car}</span>
          <span className="block truncate text-[12.5px] text-neutral-500 tabular">
            {fmtHours(d.hours_week)} this week · pay {fmtRate(d.pay_rate, currency)} · {plural(d.trips, 'trip')}
          </span>
        </span>
      </button>
    </li>
  );
}

function Section({ title, count, children }) {
  return (
    <section aria-label={title}>
      <h3 className="flex items-baseline justify-between px-4 pb-1 pt-4 text-[12px] font-semibold uppercase tracking-wider text-neutral-400">
        <span>{title}</span>
        <span className="tabular">{count}</span>
      </h3>
      <ul className="divide-y divide-neutral-100">{children}</ul>
    </section>
  );
}

/**
 * "Choose a driver": every driver of the city (GET /api/drivers, refreshed
 * while open), the demo drivers pinned on top. Picking one opens that driver
 * in this Driver tab.
 */
export function DriverPicker({ currentId, personaIds = [], currency, onSelect, onClose, refreshMs = REFRESH_MS }) {
  const backend = useBackend();
  const titleId = useId();
  const [state, setState] = useState({ rows: null, error: null });
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let alive = true;
    const load = () => Promise.resolve().then(() => backend.drivers()).then(
      (rows) => { if (alive) setState({ rows: Array.isArray(rows) ? rows : [], error: null }); },
      (error) => { if (alive) setState((s) => ({ rows: s.rows, error })); },
    );
    load();
    const id = setInterval(load, refreshMs);
    return () => { alive = false; clearInterval(id); };
  }, [backend, refreshMs, nonce]);

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose?.(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const rows = state.rows ?? [];
  const shown = filterDrivers(rows, { filter, query });
  const pinnedIds = new Set(personaIds);
  const pinned = personaIds.map((id) => shown.find((d) => d.id === id)).filter(Boolean);
  const rest = sortDrivers(shown.filter((d) => !pinnedIds.has(d.id)));
  const online = rows.filter((d) => d.online).length;
  const chip = FILTERS.find((f) => f.id === filter) ?? FILTERS[0];
  const typed = query.trim();

  return (
    <div role="dialog" aria-modal="true" aria-labelledby={titleId} className="absolute inset-0 z-40 flex animate-slide-up flex-col bg-white">
      <div className="ff-safe-top relative z-10 bg-white px-4 pb-2.5 shadow-[0_10px_24px_-18px_rgba(0,0,0,0.35)]">
        <div className="flex items-start justify-between gap-3 pb-3 pt-1">
          <div className="min-w-0">
            <h2 id={titleId} className="text-[22px] font-bold leading-tight tracking-tight">Choose a driver</h2>
            <p className="text-[13px] text-neutral-500 tabular">
              {state.rows ? `${rows.length} drivers · ${online} online now` : 'Loading the drivers…'}
            </p>
          </div>
          <button type="button" aria-label="Close" onClick={onClose}
            className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-neutral-100 transition hover:bg-neutral-200">
            <X size={18} />
          </button>
        </div>
        <label className="flex h-11 items-center gap-2.5 rounded-xl bg-neutral-100 px-3 ring-neutral-950 focus-within:ring-1">
          <Search size={17} className="shrink-0 text-neutral-500" aria-hidden />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search drivers by name, area or car"
            placeholder="Name, area or car"
            className="min-w-0 flex-1 appearance-none bg-transparent text-[15px] font-medium outline-none placeholder:text-neutral-500 [&::-webkit-search-cancel-button]:hidden"
          />
          {query && (
            <button type="button" aria-label="Clear the search" onClick={() => setQuery('')}
              className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-neutral-300/70 text-neutral-700">
              <X size={13} strokeWidth={3} />
            </button>
          )}
        </label>
        {/* the chips scroll sideways; the right edge fades so the cut-off chip reads as "more" */}
        <div role="radiogroup" aria-label="Show"
          className="-mx-4 mt-2.5 flex gap-1.5 overflow-x-auto px-4 pb-0.5 no-scrollbar [mask-image:linear-gradient(to_right,#000_86%,transparent)]">
          {FILTERS.map((f) => {
            const n = rows.filter(f.test).length;
            const on = f.id === filter;
            return (
              <button key={f.id} type="button" role="radio" aria-checked={on} onClick={() => setFilter(f.id)}
                disabled={Boolean(state.rows) && n === 0 && !on}
                className={`inline-flex h-8 shrink-0 items-center gap-1 rounded-full px-3 text-[13px] font-semibold transition-colors disabled:opacity-40 ${on ? 'bg-neutral-950 text-white' : 'bg-neutral-100 text-neutral-700 hover:bg-neutral-200'}`}>
                {f.label}
                {state.rows && <span className={`tabular ${on ? 'text-white/60' : 'text-neutral-400'}`}>{n}</span>}
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto pb-10 no-scrollbar">
        {state.error && (
          <div className="px-4 pt-4">
            <ErrorBox error={state.error} onRetry={() => setNonce((k) => k + 1)} title="Could not load the drivers" />
          </div>
        )}
        {!state.rows && !state.error && (
          <div className="space-y-4 px-4 pt-5">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="flex items-center gap-3">
                <Skeleton className="h-10 w-10" rounded="rounded-full" />
                <div className="flex-1 space-y-1.5"><Skeleton className="h-4 w-36" /><Skeleton className="h-3 w-52" /></div>
              </div>
            ))}
          </div>
        )}
        {pinned.length > 0 && (
          <Section title="Demo drivers" count={pinned.length}>
            {pinned.map((d) => <DriverRow key={d.id} d={d} current={d.id === currentId} currency={currency} onSelect={onSelect} />)}
          </Section>
        )}
        {rest.length > 0 && (
          <Section title="All other drivers" count={rest.length}>
            {rest.map((d) => <DriverRow key={d.id} d={d} current={d.id === currentId} currency={currency} onSelect={onSelect} />)}
          </Section>
        )}
        {state.rows && shown.length === 0 && (
          <div className="flex flex-col items-center px-8 py-12 text-center text-neutral-500">
            <UsersRound size={22} className="mb-2" aria-hidden />
            <div className="text-[14px]">
              {typed ? `No driver matches “${typed}”` : chip.id === 'all' ? 'No drivers right now' : `No ${chip.label.toLowerCase()} drivers right now`}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
