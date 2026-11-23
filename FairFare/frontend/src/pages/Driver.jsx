import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CalendarDays, CircleCheck, Sparkles, UserRoundCheck } from 'lucide-react';
import { useAsync, useBackend, useCityGeo, useLive, useLiveState, useNow, useSession, useStoreApi } from '../api/backend';
import { CityMap } from '../map/CityMap';
import { PhoneFrame } from '../components/PhoneFrame';
import { DemoPill } from '../components/DemoPill';
import { Overlay } from '../components/Overlay';
import { LoadingOverlay } from '../components/LoadingOverlay';
import { ErrorBox } from '../components/ErrorBox';
import { Skeleton } from '../components/Skeleton';
import { useSize } from '../lib/useSize';
import { fmtMoney, fmtRate, firstName } from '../lib/format';
import { DecisionLoader } from '../components/DecisionSheet';
import { PausedBanner } from '../components/PausedBanner';
import { GoButton, IdleSheet, OfferCard, OfflineSheet, RepositionSheet, TripSheet, WeekSheet } from './driver/DriverPanels';
import { DriverPicker, DriverTabs } from './driver/DriverPicker';
import { ridesGoneElsewhere } from './driver/elsewhere';

const ELSEWHERE_MS = 9000;

export default function Driver() {
  const backend = useBackend();
  const store = useStoreApi();
  const [params, setParams] = useSearchParams();
  const { session, error: sessionError, retry } = useSession();
  const currency = session?.currency ?? '$';
  const personas = useAsync(() => backend.personas(), [backend, session?.city]);
  const list = personas.data ?? [];
  const urlId = params.get('id');
  const id = urlId != null && urlId !== '' ? Number(urlId) : (session?.persona_ids?.[0] ?? list[0]?.id ?? null);

  useLive('driver', id, id != null);
  const selMe = useCallback((s) => (id != null ? s.personas[id] ?? null : null), [id]);
  const live = useLiveState(selMe);
  useEffect(() => {
    if (id == null) return;
    backend.driver(id).then((p) => store.dispatch({ type: 'persona', driver: p }), () => {});
  }, [backend, store, id]);
  const me = live ?? list.find((p) => p.id === id) ?? null;
  const geo = useCityGeo(session?.city);

  // offer countdown from expires_in_s, measured on this tab's clock
  const deadlines = useRef(new Map());
  const offer = me?.offer ?? null;
  if (offer) {
    const due = performance.now() + offer.expires_in_s * 1000;
    const prev = deadlines.current.get(offer.id);
    if (prev == null || Math.abs(prev - due) > 1500) deadlines.current.set(offer.id, due);
  }
  const now = useNow(100, Boolean(offer));
  const secondsLeft = offer ? Math.max(0, (deadlines.current.get(offer.id) - now) / 1000) : 0;

  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(null);
  const act = async (fn) => {
    setBusy(true);
    setActionError(null);
    try {
      const p = await fn();
      if (p?.id != null) store.dispatch({ type: 'persona', driver: p });
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(false);
    }
  };

  // "A rider's ride went to Suresh · Why?": a rider-tab ride assigned or offered to another
  // driver explains the rule's choice when the offer does not come here
  const [elsewhere, setElsewhere] = useState(null); // {event, name, k}
  const [whyId, setWhyId] = useState(null);
  const idRef = useRef(id);
  idRef.current = id;
  const namesRef = useRef(new Map());
  namesRef.current = new Map(list.map((p) => [p.id, firstName(p.name)]));
  useEffect(() => {
    setElsewhere(null);
    let last = store.getState().events[0] ?? null; // only what happens from now on
    const shown = new Set();
    return store.subscribe(() => {
      const s = store.getState();
      const head = s.events[0] ?? null;
      if (head === last) return;
      const fresh = [];
      for (const e of s.events) { if (e === last) break; fresh.push(e); }
      last = head;
      const riderRides = new Set(Object.keys(s.rides).map(Number));
      const hit = ridesGoneElsewhere(fresh, idRef.current, { known: s.events, riderRides })
        .find((e) => !shown.has(`${e.ride_id}:${e.driver_id}`));
      if (!hit) return;
      shown.add(`${hit.ride_id}:${hit.driver_id}`);
      setElsewhere({ event: hit, name: namesRef.current.get(hit.driver_id) ?? null, k: `${hit.ride_id}:${hit.driver_id}` });
    });
  }, [store, id]);
  // a driver who is not a persona: the name comes with the decision
  const missingName = elsewhere && !elsewhere.name && elsewhere.event.decision_id != null ? elsewhere : null;
  useEffect(() => {
    if (!missingName) return;
    backend.decision(missingName.event.decision_id).then(
      (d) => setElsewhere((t) => (t?.k === missingName.k ? { ...t, name: firstName(d.chosen_name) } : t)),
      () => {},
    );
  }, [backend, missingName]);
  useEffect(() => {
    if (!elsewhere) return undefined;
    const t = setTimeout(() => setElsewhere(null), ELSEWHERE_MS);
    return () => clearTimeout(t);
  }, [elsewhere?.k]); // eslint-disable-line react-hooks/exhaustive-deps

  // trip summary toast when a new trip lands in "recent"
  const [toast, setToast] = useState(null);
  const lastTrip = useRef(undefined);
  const head = me?.recent?.[0];
  useEffect(() => {
    if (!me) return undefined;
    const key = head ? `${head.ride_id}:${head.t}` : null;
    if (lastTrip.current === undefined || lastTrip.current?.id !== me.id) {
      lastTrip.current = { id: me.id, key };
      return undefined;
    }
    if (key && key !== lastTrip.current.key) {
      setToast({ ...head, k: key });
      lastTrip.current = { id: me.id, key };
      const t = setTimeout(() => setToast(null), 4200);
      return () => clearTimeout(t);
    }
    return undefined;
  }, [me, head]);

  const [weekOpen, setWeekOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const drive = (did) => {
    setParams({ ...Object.fromEntries(params), id: String(did) }, { replace: true });
    setWeekOpen(false);
    setPickerOpen(false);
  };
  const closePicker = useCallback(() => setPickerOpen(false), []);
  const [sheetRef, sheetSize] = useSize({ box: 'border' });
  const padding = useMemo(() => ({ top: 150, bottom: Math.round((sheetSize.height || 260) + 30), left: 40, right: 40 }), [sheetSize.height]);

  const status = me?.status ?? 'offline';
  const ride = me?.ride ?? null;
  const mapProps = useMemo(() => {
    const pins = [];
    let fit = null;
    let follow = null;
    if (!me) return { pins, fit, follow };
    if (offer) {
      pins.push({ id: 'p', kind: 'pickup', lat: offer.pickup.lat, lon: offer.pickup.lon, label: 'Pickup' });
      pins.push({ id: 'd', kind: 'dropoff', lat: offer.dropoff.lat, lon: offer.dropoff.lon });
      fit = { key: `offer:${offer.id}`, points: [[me.lon, me.lat], [offer.pickup.lon, offer.pickup.lat], [offer.dropoff.lon, offer.dropoff.lat]], maxZoom: 15 };
    } else if (status === 'to_pickup' && ride) {
      pins.push({ id: 'p', kind: 'pickup', lat: ride.pickup.lat, lon: ride.pickup.lon, label: ride.pickup.name });
      fit = { key: `pick:${ride.id}`, points: [[me.lon, me.lat], [ride.pickup.lon, ride.pickup.lat]], maxZoom: 15.5 };
    } else if (status === 'on_trip' && ride) {
      pins.push({ id: 'd', kind: 'dropoff', lat: ride.dropoff.lat, lon: ride.dropoff.lon, label: ride.dropoff.name });
      fit = { key: `trip:${ride.id}`, points: [[me.lon, me.lat], [ride.dropoff.lon, ride.dropoff.lat]], maxZoom: 15.5 };
    } else {
      fit = { key: `me:${me.id}:${status === 'offline' ? 'off' : 'on'}`, points: [[me.lon, me.lat]], zoom: 14.6 };
      if (status !== 'offline') follow = me.id;
      // offline drivers are not in the live ticks: show where the car is parked
      else pins.push({ id: 'parked', kind: 'parked', lat: me.lat, lon: me.lon });
    }
    return { pins, fit, follow };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me?.id, offer?.id, status, ride?.id, Boolean(me)]);

  let sheet;
  if (sessionError && !session) sheet = <ErrorBox error={sessionError} onRetry={retry} title="FairFare is not available" />;
  else if (personas.error && !me) sheet = <ErrorBox error={personas.error} onRetry={personas.reload} title="Could not load the drivers" />;
  else if (!me) sheet = <div className="space-y-3 py-1"><Skeleton className="h-6 w-40" /><Skeleton className="h-16 w-full" rounded="rounded-2xl" /></div>;
  else if (status === 'offline') sheet = <OfflineSheet me={me} currency={currency} />;
  else if (status === 'to_pickup' || status === 'on_trip') sheet = <TripSheet me={me} currency={currency} />;
  else if (status === 'repositioning' && me.reposition) sheet = <RepositionSheet me={me} />;
  else sheet = <IdleSheet me={me} currency={currency} />;

  const showGo = me && !offer && (status === 'offline' || status === 'idle' || status === 'repositioning');

  return (
    <PhoneFrame clock={session?.clock} label="FairFare driver app">
      <div className="absolute inset-0">
        {geo.data && me ? (
          <CityMap
            theme="light"
            geo={geo.data}
            cars={[me.id]}
            selfId={me.id}
            route={status === 'to_pickup' || status === 'on_trip' ? ride?.route : null}
            repositions={status === 'repositioning'}
            pins={mapProps.pins}
            fit={mapProps.fit}
            follow={mapProps.follow}
            padding={padding}
          />
        ) : (
          <div className="skeleton absolute inset-0" />
        )}
      </div>

      {/* top: persona switcher and earnings */}
      <div className="ff-safe-top pointer-events-none absolute inset-x-0 top-0 z-20 space-y-2.5 px-4">
        {list.length > 0 ? (
          <DriverTabs personas={list} currentId={id} current={me} open={pickerOpen} onPick={drive} onOpenAll={() => setPickerOpen(true)} />
        ) : (
          <Skeleton className="h-[38px] w-full" rounded="rounded-full" />
        )}
        {/* three columns: the pay pill stays centred whether or not the demo pill is shown */}
        <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-2">
          <div className="justify-self-start"><DemoPill /></div>
          {me && (
            <button type="button" onClick={() => setWeekOpen(true)}
              className="pointer-events-auto flex flex-col items-center rounded-[20px] bg-neutral-950 px-5 py-2 text-white shadow-[0_12px_30px_-10px_rgba(0,0,0,0.55)] transition active:scale-95">
              <span className="text-[20px] font-bold leading-tight tracking-tight tabular">{fmtMoney(me.today.earnings, currency)}</span>
              <span className="text-[11px] font-medium text-white/60 tabular">pay today · {fmtRate(me.week.rate, currency)} this week</span>
            </button>
          )}
          {me && (
            <button type="button" aria-label="My week" onClick={() => setWeekOpen(true)}
              className="pointer-events-auto grid h-11 w-11 place-items-center justify-self-end rounded-full bg-white shadow-[0_6px_20px_-6px_rgba(0,0,0,0.35)]">
              <CalendarDays size={19} />
            </button>
          )}
        </div>

        <PausedBanner session={session} />

        {/* toasts: a finished trip, a rider's ride that went to another driver */}
        {toast && (
          <div key={toast.k} className="animate-toast rounded-2xl bg-neutral-950 px-4 py-3 text-white shadow-2xl">
            <div className="flex items-center gap-3">
              <CircleCheck size={22} className="text-accent" />
              <div className="min-w-0 flex-1">
                <div className="text-[14px] font-semibold">Trip complete</div>
                <div className="truncate text-[12.5px] text-white/60">{toast.from} → {toast.to}</div>
              </div>
              <div className="text-right">
                <div className="text-[18px] font-bold leading-tight text-accent tabular">+{fmtMoney(toast.earn, currency)}</div>
                <div className="text-[11px] font-medium text-white/55">pay</div>
              </div>
            </div>
          </div>
        )}
        {elsewhere && (
          <button key={elsewhere.k} type="button"
            onClick={() => { setWhyId(elsewhere.event.decision_id); setElsewhere(null); }}
            disabled={elsewhere.event.decision_id == null}
            style={{ animationDuration: `${ELSEWHERE_MS}ms` }}
            className="pointer-events-auto flex w-full animate-toast items-center gap-3 rounded-2xl bg-white px-4 py-3 text-left shadow-[0_14px_36px_-12px_rgba(0,0,0,0.45)] ring-1 ring-black/5 transition active:scale-[0.99]">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-neutral-100"><UserRoundCheck size={18} /></span>
            <span className="min-w-0 flex-1 text-[14px] font-semibold leading-snug">
              A rider's ride went to {elsewhere.name ?? 'another driver'}
            </span>
            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-neutral-950 px-3 py-1.5 text-[12.5px] font-semibold text-white">
              <Sparkles size={12} /> Why?
            </span>
          </button>
        )}
      </div>

      {/* bottom: offer card or sheet */}
      <div ref={sheetRef} className="absolute inset-x-0 bottom-0 z-20">
        {showGo && (
          <div className="mb-4 flex justify-center">
            <GoButton online={status !== 'offline'} busy={busy} onClick={() => act(() => backend.setOnline(me.id, status === 'offline'))} />
          </div>
        )}
        {offer ? (
          <div className="px-3 pb-8">
            <OfferCard
              offer={offer} secondsLeft={secondsLeft} total={session?.offer_timeout_s ?? 15} currency={currency} busy={busy}
              onAccept={() => act(() => backend.acceptOffer(offer.id))}
              onDecline={() => act(() => backend.declineOffer(offer.id))}
            />
          </div>
        ) : (
          <div className="rounded-t-[28px] bg-white px-5 pb-9 pt-2.5 shadow-[0_-12px_40px_-14px_rgba(0,0,0,0.28)]">
            <div className="mx-auto mb-3.5 h-1.5 w-10 rounded-full bg-neutral-200" />
            {actionError && <ErrorBox className="mb-3" error={actionError} title="That did not work" />}
            {sheet}
          </div>
        )}
      </div>

      <Overlay open={weekOpen && Boolean(me)} onClose={() => setWeekOpen(false)} label="My week">
        {me && <WeekSheet me={me} currency={currency} />}
      </Overlay>

      <Overlay open={whyId != null} onClose={() => setWhyId(null)} label="Decision: why this driver">
        {whyId != null && <DecisionLoader id={whyId} currency={currency} onClose={() => setWhyId(null)} />}
      </Overlay>

      {pickerOpen && (
        <DriverPicker
          currentId={id}
          personaIds={session?.persona_ids?.length ? session.persona_ids : list.map((p) => p.id)}
          currency={currency}
          onSelect={drive}
          onClose={closePicker}
        />
      )}

      <LoadingOverlay session={session} />
    </PhoneFrame>
  );
}
