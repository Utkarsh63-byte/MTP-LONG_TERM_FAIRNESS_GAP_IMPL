import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Briefcase, ChevronLeft, GraduationCap, Hospital, Landmark, MapPin, MapPinned, Plane, Search,
  ShoppingBag, Train, Trees, Trophy, X,
} from 'lucide-react';
import { useBackend } from '../../api/backend';
import { haversineKm } from '../../api/geo';
import { fmtKm, fmtKmLong } from '../../lib/format';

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

// the city's own places and zones are inside the service area: a pickup or a drop-off
const SERVED = { in_area: true, outside_km: 0, can_pickup: true, can_dropoff: true };

/** The city's own places and zones as search items (shown at once, before the server answers). */
export function searchItems(geo) {
  if (!geo) return [];
  const zoneName = new Map((geo.nodes || []).map((n) => [n.node_id, n.name]));
  const places = (geo.places || []).map((p) => {
    const zone = zoneName.get(p.node_id) ?? null;
    return { key: `p:${p.name}`, name: p.name, label: zone ?? '', lat: p.lat, lon: p.lon, kind: p.kind, zone, source: 'place', ...SERVED };
  });
  const taken = new Set(places.map((p) => lower(p.name)));
  const zones = (geo.nodes || [])
    .filter((n) => !taken.has(lower(n.name)))
    .map((n) => ({ key: `z:${n.node_id}`, name: n.name, label: n.name, lat: n.lat, lon: n.lon, kind: 'area', zone: n.name, source: 'zone', ...SERVED }));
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

/** A server SearchResult as a list item (older servers did not say where a result can be used). */
export function toItem(r) {
  const inArea = r.in_area !== false;
  return {
    key: `${r.source}:${r.name}:${r.lat},${r.lon}`, name: r.name, label: r.label ?? '', lat: r.lat, lon: r.lon,
    kind: r.kind, zone: r.zone ?? null, in_area: inArea, source: r.source,
    outside_km: Number.isFinite(r.outside_km) ? r.outside_km : 0,
    can_pickup: typeof r.can_pickup === 'boolean' ? r.can_pickup : inArea,
    can_dropoff: typeof r.can_dropoff === 'boolean' ? r.can_dropoff : inArea,
  };
}

const norm = (q) => lower(q).split(/\s+/).filter(Boolean).join(' ');

/**
 * The server's rank of a result for a query: [name, area]. Name: 0 exact, 1 starts
 * with the query, 2 anything else; area: 0 inside, 1 a possible drop-off, 2 too far.
 */
export function serverRank(it, q) {
  const n = lower(it.name);
  const s = norm(q);
  return [n === s ? 0 : n.startsWith(s) ? 1 : 2, it.in_area !== false ? 0 : it.can_dropoff ? 1 : 2];
}
const before = (a, b) => a[0] - b[0] || a[1] - b[1];

/** Same name within 150 m, or the same name and address (rows nobody could tell apart). */
function isDup(list, it) {
  return list.some((x) => lower(x.name) === lower(it.name)
    && (haversineKm(x, it) < DUP_KM || lower(x.label) === lower(it.label)));
}

/**
 * One ranked list. Before the server answers: the city's matching places. Once it
 * answers: its results in its order, and the city's matches it left out placed by
 * the same rank (after the server's results of that rank).
 */
export function rankedList(local, remote, q) {
  if (!remote?.length) return local;
  const out = [];
  for (const r of remote) {
    const it = r.key ? r : toItem(r);
    if (!isDup(out, it)) out.push(it);
  }
  for (const it of local) {
    if (isDup(out, it)) continue;
    const k = serverRank(it, q);
    let at = 0;
    for (let i = out.length - 1; i >= 0; i -= 1) {
      if (before(serverRank(out[i], q), k) <= 0) { at = i + 1; break; }
    }
    out.splice(at, 0, it);
  }
  return out;
}

/**
 * What a row allows for the field being edited: {selectable, note, badge}. Pickups
 * only inside the service area; drop-offs also outside it, up to the server's limit.
 */
export function rowState(it, field, where) {
  if (field === 'pickup') {
    return it.can_pickup
      ? { selectable: true, note: null, badge: null }
      : { selectable: false, note: `Pickups only inside FairFare's ${where} area`, badge: null };
  }
  if (!it.can_dropoff) return { selectable: false, note: `Too far: ${fmtKmLong(it.outside_km)} outside the area`, badge: null };
  if (it.outside_km > 0) return { selectable: true, note: null, badge: `${fmtKmLong(it.outside_km)} outside the area` };
  return { selectable: true, note: null, badge: null };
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

/**
 * One result. `state` says whether it can be picked for this field, with the reason
 * when it cannot (note) or how far outside the area an allowed drop-off is (badge).
 * `from` (the pickup, while choosing the drop-off) adds the straight-line distance.
 */
function Row({ it, from, onPick, state }) {
  const Icon = kindIcon(it.kind);
  const off = !state.selectable;
  const zone = rowZone(it);
  const km = from && !off ? haversineKm(from, it) : null;
  return (
    <li>
      <button type="button" data-testid="place-row" disabled={off}
        onClick={() => onPick({ lat: it.lat, lon: it.lon, name: it.name })}
        className={`flex w-full items-center gap-3.5 px-5 py-3 text-left transition-colors ${off ? 'cursor-not-allowed' : 'hover:bg-neutral-50 active:bg-neutral-100'}`}>
        <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-full bg-neutral-100 ${off ? 'opacity-45' : ''}`}><Icon size={18} /></span>
        <span className="flex min-w-0 flex-1 items-center gap-3 border-b border-neutral-100 pb-3 pt-0.5">
          <span className="min-w-0 flex-1">
            <span data-name className={`block truncate text-[15.5px] font-semibold ${off ? 'text-neutral-400' : ''}`}>{it.name}</span>
            <span className={`block truncate text-[13px] ${off ? 'text-neutral-400' : 'text-neutral-500'}`}>{rowSubtitle(it)}</span>
            {state.note && <span className="mt-0.5 block text-[12px] font-medium leading-snug text-neutral-500">{state.note}</span>}
            {state.badge && (
              <span className="mt-1 inline-flex rounded-md bg-amber-50 px-1.5 py-0.5 text-[11.5px] font-semibold text-amber-800 ring-1 ring-amber-200 tabular">{state.badge}</span>
            )}
          </span>
          {!off && (zone || km != null) && (
            <span className="max-w-[40%] shrink-0 text-right">
              {zone && <span className="block truncate text-[12px] font-medium text-neutral-500">{zone}</span>}
              {km != null && (
                <span className="block text-[12px] text-neutral-400 tabular" title="Straight-line distance from your pickup">{fmtKm(km)}</span>
              )}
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
  const list = q.trim() ? rankedList(local, remote.results, q) : local;
  const from = field === 'dropoff' ? pickup : null;
  const where = cityName || 'this city';
  const typed = q.trim();
  const showOffline = !remote.pending && !remote.online && typed.length >= MIN_CHARS;
  const showEmpty = typed && !remote.pending && list.length === 0;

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
        {!typed && <GroupTitle>Places in {where}</GroupTitle>}
        <ul>
          {list.map((it) => <Row key={it.key} it={it} from={from} onPick={onPick} state={rowState(it, field, where)} />)}
        </ul>
        {remote.pending && (
          <div className="flex items-center gap-2 px-5 py-3 text-[13px] text-neutral-400" role="status">
            <Search size={14} className="animate-pulse" /> Searching OpenStreetMap…
          </div>
        )}
        {showOffline && (
          <div className="px-5 py-3 text-[13px] text-neutral-400" role="status">OpenStreetMap is not answering: showing FairFare's {where} places only</div>
        )}
        {showEmpty && (
          <div className="flex flex-col items-center px-8 py-10 text-center text-neutral-500">
            <Search size={22} className="mb-2" />
            <div className="text-[14px]">No place called “{typed}” was found</div>
          </div>
        )}
      </div>
    </div>
  );
}
