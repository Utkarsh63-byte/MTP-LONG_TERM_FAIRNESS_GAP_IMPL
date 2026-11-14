import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Briefcase, ChevronLeft, GraduationCap, Hospital, Landmark, MapPin, MapPinned, Plane, Search,
  ShoppingBag, Train, Trees, Trophy, X,
} from 'lucide-react';
import { useBackend } from '../../api/backend';
import { haversineKm } from '../../api/geo';
import { fmtKm } from '../../lib/format';

const KIND = {
  airport: [Plane, 'Airport'],
  station: [Train, 'Station'],
  landmark: [Landmark, 'Landmark'],
  business: [Briefcase, 'Business district'],
  shopping: [ShoppingBag, 'Shopping'],
  university: [GraduationCap, 'University'],
  park: [Trees, 'Park'],
  hospital: [Hospital, 'Hospital'],
  stadium: [Trophy, 'Stadium'],
  area: [MapPin, 'Neighbourhood'],
  place: [MapPinned, 'Place'],
};

const SEARCH_LIMIT = 8;
const MIN_CHARS = 2; // shorter queries are answered from the city's own places
const DEBOUNCE_MS = 250;
const DUP_KM = 0.15;

export function kindIcon(kind) {
  return (KIND[kind] ?? KIND.area)[0];
}
const kindLabel = (kind) => (KIND[kind] ?? KIND.area)[1];
const lower = (s) => (s || '').toLowerCase();

/** The city's own places and zones as search items (shown at once, before the server answers). */
export function searchItems(geo) {
  if (!geo) return [];
  const zoneName = new Map((geo.nodes || []).map((n) => [n.node_id, n.name]));
  const places = (geo.places || []).map((p) => {
    const zone = zoneName.get(p.node_id) ?? null;
    return { key: `p:${p.name}`, name: p.name, label: zone ?? '', lat: p.lat, lon: p.lon, kind: p.kind, zone, in_area: true, source: 'place' };
  });
  const taken = new Set(places.map((p) => lower(p.name)));
  const zones = (geo.nodes || [])
    .filter((n) => !taken.has(lower(n.name)))
    .map((n) => ({ key: `z:${n.node_id}`, name: n.name, label: n.name, lat: n.lat, lon: n.lon, kind: 'area', zone: n.name, in_area: true, source: 'zone' }));
  return [...places, ...zones];
}

export function filterItems(items, q, limit = 12) {
  const s = q.trim().toLowerCase();
  if (!s) return items.slice(0, limit);
  const starts = [];
  const contains = [];
  for (const it of items) {
    const n = it.name.toLowerCase();
    if (n.startsWith(s) || n.split(/\s+/).some((w) => w.startsWith(s))) starts.push(it);
    else if (n.includes(s)) contains.push(it);
  }
  return [...starts, ...contains].slice(0, limit);
}

/** A server SearchResult as a list item. */
export function toItem(r) {
  return {
    key: `${r.source}:${r.name}:${r.lat},${r.lon}`, name: r.name, label: r.label ?? '', lat: r.lat, lon: r.lon,
    kind: r.kind, zone: r.zone ?? null, in_area: r.in_area !== false, source: r.source,
  };
}

/** Local items first, then server results that are not already listed (same name within 150 m). */
export function mergeResults(local, remote) {
  const out = [...local];
  for (const r of remote || []) {
    const it = r.key ? r : toItem(r);
    const dup = out.some((x) => lower(x.name) === lower(it.name) && haversineKm(x, it) < DUP_KM);
    if (!dup) out.push(it);
  }
  return out;
}

export function splitByArea(items) {
  return { inside: items.filter((i) => i.in_area !== false), outside: items.filter((i) => i.in_area === false) };
}

/** Second line of a row: the address label, or the kind when the label only repeats the zone. */
export function rowSubtitle(it) {
  const label = (it.label || '').trim();
  if (label && lower(label) !== lower(it.name) && lower(label) !== lower(it.zone)) return label;
  return kindLabel(it.kind);
}

/** The FairFare zone a row belongs to (null for a zone itself or a place outside the area). */
export function rowZone(it) {
  return it.zone && lower(it.zone) !== lower(it.name) ? it.zone : null;
}

/**
 * `/api/search` for the typed text: debounced, at least two characters, and an
 * answer to an older query never replaces a newer one.
 */
export function usePlaceSearch(query, city) {
  const backend = useBackend();
  const [state, setState] = useState({ query: '', results: [], online: true, pending: false });
  const seq = useRef(0);
  useEffect(() => {
    const q = query.trim();
    seq.current += 1;
    const id = seq.current;
    if (q.length < MIN_CHARS) {
      setState((s) => (s.pending || s.query !== q ? { query: q, results: [], online: s.online, pending: false } : s));
      return undefined;
    }
    setState((s) => (s.pending ? s : { ...s, pending: true }));
    const timer = setTimeout(() => {
      Promise.resolve()
        .then(() => backend.search(q, city ?? undefined, SEARCH_LIMIT))
        .then(
          (res) => { if (id === seq.current) setState({ query: q, results: res?.results ?? [], online: res?.online !== false, pending: false }); },
          () => { if (id === seq.current) setState({ query: q, results: [], online: false, pending: false }); },
        );
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [backend, query, city]);
  const q = query.trim();
  // until the new answer comes, keep the earlier server results that still match
  const results = state.query === q
    ? state.results
    : state.results.filter((r) => lower(r.name).includes(lower(q)) || lower(r.label).includes(lower(q)));
  return { results, online: state.online, pending: state.pending && q.length >= MIN_CHARS };
}

function Field({ active, value, placeholder, onFocus, onChange, onClear, inputRef }) {
  return (
    <label className={`flex h-12 items-center gap-3 rounded-xl px-3 transition-colors ${active ? 'bg-neutral-100 ring-1 ring-neutral-950' : 'bg-neutral-100/70'}`}>
      <input
        ref={inputRef}
        value={value}
        placeholder={placeholder}
        onFocus={onFocus}
        onChange={(e) => onChange(e.target.value)}
        className="min-w-0 flex-1 bg-transparent text-[16px] font-medium outline-none placeholder:text-neutral-500"
      />
      {active && value && (
        <button type="button" aria-label="Clear" onClick={onClear} className="grid h-6 w-6 place-items-center rounded-full bg-neutral-300/70 text-neutral-700">
          <X size={13} strokeWidth={3} />
        </button>
      )}
    </label>
  );
}

function GroupTitle({ children }) {
  return <div className="px-5 pb-1 pt-4 text-[12px] font-semibold uppercase tracking-wider text-neutral-400">{children}</div>;
}

function Row({ it, from, onPick, disabled = false }) {
  const Icon = kindIcon(it.kind);
  const zone = disabled ? null : rowZone(it);
  const km = from && !disabled ? haversineKm(from, it) * 1.25 : null;
  return (
    <li>
      <button type="button" disabled={disabled} aria-disabled={disabled || undefined}
        onClick={() => onPick({ lat: it.lat, lon: it.lon, name: it.name })}
        className={`flex w-full items-center gap-3.5 px-5 py-3 text-left transition-colors ${disabled ? 'cursor-not-allowed opacity-45' : 'hover:bg-neutral-50 active:bg-neutral-100'}`}>
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-neutral-100"><Icon size={18} /></span>
        <span className="flex min-w-0 flex-1 items-center gap-3 border-b border-neutral-100 pb-3 pt-0.5">
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[15.5px] font-semibold">{it.name}</span>
            <span className="block truncate text-[13px] text-neutral-500">{rowSubtitle(it)}</span>
          </span>
          {(zone || km != null) && (
            <span className="max-w-[40%] shrink-0 text-right">
              {zone && <span className="block truncate text-[12px] font-medium text-neutral-500">{zone}</span>}
              {km != null && <span className="block text-[12px] text-neutral-400 tabular">{fmtKm(km)}</span>}
            </span>
          )}
        </span>
      </button>
    </li>
  );
}

/** "Plan your ride": pickup and destination with city places at once and OpenStreetMap results after. */
export function PlaceSearch({ geo, city, cityName, pickup, dropoff, field, onField, onPick, onBack, onChooseOnMap }) {
  const [q, setQ] = useState('');
  const pickRef = useRef(null);
  const dropRef = useRef(null);
  useEffect(() => {
    setQ('');
    const el = field === 'pickup' ? pickRef.current : dropRef.current;
    el?.focus({ preventScroll: true });
  }, [field]);
  const items = useMemo(() => searchItems(geo), [geo]);
  const local = filterItems(items, q, q ? 12 : 14);
  const remote = usePlaceSearch(q, city);
  const { inside, outside } = splitByArea(q.trim() ? mergeResults(local, remote.results) : local);
  const from = field === 'dropoff' ? pickup : null;
  const where = cityName || 'this city';
  const typed = q.trim();
  const showOffline = !remote.pending && !remote.online && typed.length >= MIN_CHARS;
  const showEmpty = typed && !remote.pending && inside.length === 0;

  return (
    <div className="absolute inset-0 z-30 flex animate-fade-in flex-col bg-white">
      <div className="ff-safe-top relative z-10 bg-white px-4 pb-3 shadow-[0_10px_24px_-18px_rgba(0,0,0,0.35)]">
        <div className="flex items-center gap-2 pb-3 pt-1">
          <button type="button" aria-label="Back" onClick={onBack} className="-ml-1 grid h-10 w-10 place-items-center rounded-full hover:bg-neutral-100">
            <ChevronLeft size={24} />
          </button>
          <div className="text-[17px] font-bold tracking-tight">Plan your ride</div>
        </div>
        <div className="flex gap-3">
          <div className="flex w-4 flex-col items-center pt-[19px]">
            <span className="h-2.5 w-2.5 rounded-full bg-neutral-950" />
            <span className="my-1 w-px flex-1 bg-neutral-300" />
            <span className="mb-[19px] h-2.5 w-2.5 bg-neutral-950" />
          </div>
          <div className="flex-1 space-y-2">
            <Field
              inputRef={pickRef}
              active={field === 'pickup'}
              value={field === 'pickup' ? q : pickup?.name ?? ''}
              placeholder="Pickup location"
              onFocus={() => onField('pickup')}
              onChange={setQ}
              onClear={() => setQ('')}
            />
            <Field
              inputRef={dropRef}
              active={field === 'dropoff'}
              value={field === 'dropoff' ? q : dropoff?.name ?? ''}
              placeholder="Where to?"
              onFocus={() => onField('dropoff')}
              onChange={setQ}
              onClear={() => setQ('')}
            />
          </div>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto pb-10 no-scrollbar">
        {onChooseOnMap && (
          <button type="button" onClick={onChooseOnMap}
            className="flex w-full items-center gap-3.5 px-5 pb-1 pt-3 text-left transition-colors hover:bg-neutral-50 active:bg-neutral-100">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-neutral-950 text-white"><MapPinned size={18} /></span>
            <span className="min-w-0 flex-1 border-b border-neutral-100 pb-3 pt-0.5">
              <span className="block text-[15.5px] font-semibold">Choose on the map</span>
              <span className="block text-[13px] text-neutral-500">Tap a spot to set your {field === 'pickup' ? 'pickup' : 'drop-off'}</span>
            </span>
          </button>
        )}
        {!typed && <GroupTitle>Suggestions</GroupTitle>}
        <ul>
          {inside.map((it) => <Row key={it.key} it={it} from={from} onPick={onPick} />)}
        </ul>
        {remote.pending && (
          <div className="flex items-center gap-2 px-5 py-3 text-[13px] text-neutral-400" role="status">
            <Search size={14} className="animate-pulse" /> Searching OpenStreetMap…
          </div>
        )}
        {showOffline && (
          <div className="px-5 py-3 text-[13px] text-neutral-400" role="status">Map search is offline · showing city places</div>
        )}
        {showEmpty && (
          <div className="flex flex-col items-center px-8 py-10 text-center text-neutral-500">
            <Search size={22} className="mb-2" />
            <div className="text-[14px]">No place called “{typed}” in {where}</div>
          </div>
        )}
        {outside.length > 0 && (
          <section aria-label={`Outside FairFare's ${where} area`}>
            <GroupTitle>Outside FairFare's {where} area</GroupTitle>
            <ul>
              {outside.map((it) => <Row key={it.key} it={it} from={null} onPick={() => {}} disabled />)}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
