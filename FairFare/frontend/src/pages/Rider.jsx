import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Menu } from 'lucide-react';
import { useAsync, useBackend, useCityGeo, useHref, useLive, useLiveState, useSession, useStoreApi } from '../api/backend';
import { RIDE_DONE } from '../api/contract';
import { CityMap } from '../map/CityMap';
import { PhoneFrame } from '../components/PhoneFrame';
import { DemoPill } from '../components/DemoPill';
import { Avatar } from '../components/Avatar';
import { Overlay } from '../components/Overlay';
import { DecisionLoader } from '../components/DecisionSheet';
import { LoadingOverlay } from '../components/LoadingOverlay';
import { ErrorBox } from '../components/ErrorBox';
import { Skeleton } from '../components/Skeleton';
import { PausedBanner } from '../components/PausedBanner';
import { useSize } from '../lib/useSize';
import { firstName } from '../lib/format';
import { PlaceSearch } from './rider/PlaceSearch';
import {
  ArrivingSheet, DoneSheet, EndedSheet, HomeSheet, OnTripSheet, PinSheet, QuoteSheet, SearchingSheet,
} from './rider/RiderSheets';
import { defaultPickup, demoDriversLine, demoDriversNearby, mapTapField, tapVerdict } from './rider/logic';

const RIDER = 'Asha';
const ll = (p) => (p ? [p.lon, p.lat] : null);
const round6 = (x) => Math.round(x * 1e6) / 1e6;

export default function Rider() {
  const backend = useBackend();
  const store = useStoreApi();
  const href = useHref();
  useLive('rider');
  const { session, error: sessionError, retry } = useSession();
  const geo = useCityGeo(session?.city);
  const currency = session?.currency ?? '$';

  const [phase, setPhase] = useState('home'); // home | search | quote | ride
  const [field, setField] = useState('dropoff');
  const [pickup, setPickup] = useState(null);
  const [dropoff, setDropoff] = useState(null);
  const [quote, setQuote] = useState({ data: null, error: null, loading: false });
  const [rideId, setRideId] = useState(null);
  const [requesting, setRequesting] = useState(false);
  const [requestError, setRequestError] = useState(null);
  const [whyOpen, setWhyOpen] = useState(false);
  const [rating, setRating] = useState(0);
  const [pinMode, setPinMode] = useState(false); // search phase: the map is shown to take a tap
  const [tapPin, setTapPin] = useState(null); // {lat, lon, field} while a tapped spot is being named
  const [notice, setNotice] = useState(null); // short message over the map: {text, k}
  const tapSeq = useRef(0);
  const selRide = useCallback((s) => (rideId != null ? s.rides[rideId] ?? null : null), [rideId]);
  const ride = useLiveState(selRide);
  const places = useRef({ pickup, dropoff });
  places.current = { pickup, dropoff };

  // default pickup: the session's suggested pickup (a place the demo drivers can reach), else
  // the city's first place until a suggestion arrives (e.g. while the city warms up). Once a
  // suggestion or the rider's own choice is in, the pickup stays put.
  const pickupAuto = useRef(true);
  const suggested = session?.suggested_pickup ?? null;
  const suggestedKey = suggested ? `${suggested.lat},${suggested.lon},${suggested.name}` : '';
  useEffect(() => {
    if (!pickupAuto.current || phase !== 'home') return;
    const d = defaultPickup(suggested, geo.data?.places);
    if (!d) return;
    if (d.name !== pickup?.name || d.lat !== pickup?.lat || d.lon !== pickup?.lon) setPickup(d);
    if (suggested) pickupAuto.current = false;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [suggestedKey, geo.data, phase]);

  // the demo drivers (personas), for the spotlight lines
  const personas = useAsync(() => (session?.city ? backend.personas() : Promise.resolve([])), [backend, session?.city]);
  const personaIdsKey = (session?.persona_ids ?? []).join(',');
  const personaNames = useMemo(() => {
    const byId = new Map((personas.data ?? []).map((p) => [p.id, firstName(p.name)]));
    const ids = session?.persona_ids?.length ? session.persona_ids : [...byId.keys()];
    return ids.filter((id) => byId.has(id)).map((id) => [id, byId.get(id)]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [personas.data, personaIdsKey]);
  const spotlightOn = Boolean(session?.spotlight);

  const loadQuote = useCallback(async (p, d) => {
    setQuote({ data: null, error: null, loading: true });
    try {
      const q = await backend.quote(p, d);
      setQuote({ data: q, error: null, loading: false });
    } catch (e) {
      setQuote({ data: null, error: e, loading: false });
    }
  }, [backend]);

  // set the pickup or the drop-off; quote once both are known, else ask for the other one
  const choose = (place, target) => {
    const { pickup: p0, dropoff: d0 } = places.current;
    const nextPickup = target === 'pickup' ? place : p0;
    const nextDrop = target === 'dropoff' ? place : d0;
    if (target === 'pickup') { pickupAuto.current = false; setPickup(place); } else setDropoff(place);
    setPinMode(false);
    if (nextPickup && nextDrop) {
      setPhase('quote');
      loadQuote(nextPickup, nextDrop);
    } else {
      setField(nextPickup ? 'dropoff' : 'pickup');
      setPhase('search');
    }
  };
  const pick = (place) => choose(place, field);

  // a tap on the map: drop the pin, name the spot (/api/reverse), then quote as usual
  const tapTarget = !requesting && (phase !== 'search' || pinMode) ? mapTapField(phase, field) : null;
  const tapMap = async ({ lat, lon }) => {
    const target = tapTarget;
    if (!target) return;
    tapSeq.current += 1;
    const id = tapSeq.current;
    const point = { lat: round6(lat), lon: round6(lon) };
    setTapPin({ ...point, field: target });
    setNotice(null);
    let place;
    try {
      const r = await backend.reverse(point.lat, point.lon, session?.city);
      if (id !== tapSeq.current) return;
      const verdict = tapVerdict(r, target, session?.city_name); // the same rules as the search rows
      if (!verdict.ok) {
        setTapPin(null);
        setNotice({ text: verdict.text, k: id });
        return;
      }
      place = { ...point, name: r?.name || 'Pinned location' };
    } catch {
      if (id !== tapSeq.current) return;
      place = { ...point, name: 'Pinned location' };
    }
    setTapPin(null);
    choose(place, target);
  };
  useEffect(() => {
    if (!notice) return undefined;
    const t = setTimeout(() => setNotice(null), 3500);
    return () => clearTimeout(t);
  }, [notice]);

  const request = async () => {
    setRequesting(true);
    setRequestError(null);
    try {
      const r = await backend.requestRide(pickup, dropoff, RIDER);
      store.dispatch({ type: 'ride', ride: r });
      setRideId(r.id);
      setRating(0);
      setPhase('ride');
    } catch (e) {
      setRequestError(e);
    } finally {
      setRequesting(false);
    }
  };

  const cancel = async () => {
    if (rideId == null) return;
    try {
      const r = await backend.cancelRide(rideId);
      store.dispatch({ type: 'ride', ride: r });
    } catch { /* the next update shows the real state */ }
  };

  const finish = () => {
    if (ride?.status === 'completed' && ride.dropoff) {
      pickupAuto.current = false; // the rider is now where the last ride ended
      setPickup(ride.dropoff);
    }
    setDropoff(null);
    setRideId(null);
    setQuote({ data: null, error: null, loading: false });
    setWhyOpen(false);
    setPhase('home');
  };

  const retryRide = () => {
    setRideId(null);
    setPhase('quote');
    loadQuote(pickup, dropoff);
  };

  // follow the ride over the socket; poll as a fallback when updates stop
  const lastSeen = useRef(0);
  useEffect(() => { lastSeen.current = performance.now(); }, [ride]);
  const active = ride && !RIDE_DONE.includes(ride.status);
  useEffect(() => {
    if (rideId == null || !active) return undefined;
    const id = setInterval(() => {
      if (performance.now() - lastSeen.current < 3500) return;
      backend.ride(rideId).then((r) => store.dispatch({ type: 'ride', ride: r }), () => {});
    }, 2500);
    return () => clearInterval(id);
  }, [backend, store, rideId, active]);

  // the sheet height (with its padding) pads the map camera and lifts the attribution above it
  const [sheetRef, sheetSize] = useSize({ box: 'border' });
  const padding = useMemo(() => ({ top: 124, bottom: Math.round((sheetSize.height || 300) + 24), left: 40, right: 40 }), [sheetSize.height]);

  const status = phase === 'ride' ? ride?.status : null;
  const driverId = ride?.driver?.id ?? null;
  const onLeg = status === 'arriving' || status === 'on_trip';

  const map = useMemo(() => {
    const pins = [];
    let preview = null;
    let fit = null;
    const movingPickup = tapPin?.field === 'pickup';
    if (phase === 'home' || phase === 'search') {
      if (pickup && !movingPickup) pins.push({ id: 'p', kind: 'pickup', lat: pickup.lat, lon: pickup.lon, label: pickup.name });
      if (pickup) {
        fit = pinMode
          ? { key: `pin:${field}:${pickup.name}`, points: [ll(pickup), ...(dropoff ? [ll(dropoff)] : [])], zoom: 13.2, maxZoom: 13.6 }
          : { key: `home:${pickup.name}`, points: [ll(pickup)], zoom: 14.3 };
      }
    } else if (phase === 'quote' || status === 'searching' || status === 'offered') {
      if (pickup && !movingPickup) pins.push({ id: 'p', kind: 'pickup', lat: pickup.lat, lon: pickup.lon, label: pickup.name });
      if (dropoff && !(tapPin && !movingPickup)) pins.push({ id: 'd', kind: 'dropoff', lat: dropoff.lat, lon: dropoff.lon });
      if (pickup && dropoff && !tapPin) preview = { from: pickup, to: dropoff };
      fit = { key: `quote:${pickup?.name}:${dropoff?.name}`, points: [ll(pickup), ll(dropoff)] };
    } else if (status === 'arriving' && ride) {
      pins.push({ id: 'p', kind: 'pickup', lat: ride.pickup.lat, lon: ride.pickup.lon, label: 'Pickup' });
      fit = { key: `arr:${ride.id}`, points: [ll(ride.driver), ll(ride.pickup)], maxZoom: 15.2 };
    } else if (status === 'on_trip' && ride) {
      pins.push({ id: 'd', kind: 'dropoff', lat: ride.dropoff.lat, lon: ride.dropoff.lon, label: ride.dropoff.name });
      fit = { key: `trip:${ride.id}`, points: [ll(ride.pickup), ll(ride.dropoff), ...(ride.route || [])] };
    } else if (ride && RIDE_DONE.includes(status)) {
      pins.push({ id: 'd', kind: 'dropoff', lat: ride.dropoff.lat, lon: ride.dropoff.lon });
      fit = { key: `done:${ride.id}`, points: [ll(ride.dropoff)], zoom: 14.5 };
    }
    // the tapped spot, while its name is looked up
    if (tapPin) pins.push({ id: 'tap', kind: tapPin.field === 'pickup' ? 'pickup' : 'dropoff', lat: tapPin.lat, lon: tapPin.lon, label: 'Finding the address…' });
    return { pins, preview, fit };
  }, [phase, pickup, dropoff, status, ride, tapPin, pinMode, field]);

  // popular destinations from the pickup at this weekday and hour (the server's trip data);
  // asked again when the pickup or the simulated hour changes, hidden when there are none
  const hourKey = (session?.clock ?? '').replace(/:\d{2}$/, '');
  const popular = useAsync(
    () => (pickup && session?.city ? backend.suggestions(pickup.lat, pickup.lon, 3) : Promise.resolve([])),
    [backend, session?.city, pickup?.lat, pickup?.lon, hourKey],
  );
  const suggestions = useMemo(
    () => (Array.isArray(popular.data) ? popular.data : []).filter((p) => p.name !== pickup?.name),
    [popular.data, pickup],
  );

  // spotlight lines, read from the live ticks (strings, so ticks re-render only when they change)
  const selDemoLine = useCallback(
    (s) => (spotlightOn && phase === 'home' ? demoDriversLine(demoDriversNearby(s.tick?.drivers, personaNames, pickup)) : null),
    [spotlightOn, phase, personaNames, pickup],
  );
  const demoLine = useLiveState(selDemoLine);
  const learnHref = href('/learn');

  let sheet;
  if (sessionError && !session) {
    sheet = <ErrorBox error={sessionError} onRetry={retry} title="FairFare is not available" />;
  } else if (!geo.data) {
    sheet = geo.error ? <ErrorBox error={geo.error} onRetry={geo.reload} title="Could not load the city" /> : (
      <div className="space-y-3 py-1"><Skeleton className="h-4 w-32" /><Skeleton className="h-14 w-full" rounded="rounded-2xl" /><Skeleton className="h-10 w-full" /></div>
    );
  } else if (phase === 'quote') {
    sheet = (
      <QuoteSheet
        pickup={pickup} dropoff={dropoff} quote={quote.data} loading={quote.loading} error={quote.error}
        onRetry={() => loadQuote(pickup, dropoff)} onRequest={request} requesting={requesting} requestError={requestError}
        onEdit={() => { setField('dropoff'); setPhase('search'); }} currency={currency} clock={session?.clock}
        cityName={session?.city_name} algorithm={session?.algorithm} algorithmName={session?.algorithm_name} learnHref={learnHref}
      />
    );
  } else if (phase === 'search' && pinMode) {
    sheet = <PinSheet field={field} cityName={session?.city_name} onBack={() => setPinMode(false)} />;
  } else if (phase === 'ride' && ride) {
    if (status === 'searching' || status === 'offered') sheet = <SearchingSheet ride={ride} onCancel={cancel} currency={currency} session={session} />;
    else if (status === 'arriving') sheet = <ArrivingSheet ride={ride} onWhy={() => setWhyOpen(true)} onCancel={cancel} />;
    else if (status === 'on_trip') sheet = <OnTripSheet ride={ride} clock={session?.clock} onWhy={() => setWhyOpen(true)} />;
    else if (status === 'completed') sheet = <DoneSheet ride={ride} rating={rating} onRate={setRating} onDone={finish} currency={currency} />;
    else sheet = <EndedSheet ride={ride} onRetry={retryRide} onHome={finish} />;
  } else {
    sheet = (
      <HomeSheet
        clock={session?.clock} pickup={pickup} suggestions={suggestions} demoLine={demoLine}
        onWhereTo={() => { setField('dropoff'); setPhase('search'); }}
        onPick={(p) => choose({ lat: p.lat, lon: p.lon, name: p.name }, 'dropoff')}
        onEditPickup={() => { setField('pickup'); setPhase('search'); }}
      />
    );
  }

  return (
    <PhoneFrame clock={session?.clock} label="FairFare rider app">
      <div className="absolute inset-0">
        {geo.data ? (
          <CityMap
            theme="light"
            geo={geo.data}
            cars={onLeg && driverId != null ? [driverId] : 'all'}
            carStyle="neutral"
            highlight={onLeg && driverId != null ? [driverId] : []}
            route={onLeg ? ride?.route : null}
            preview={map.preview}
            pins={map.pins}
            fit={map.fit}
            padding={padding}
            onMapClick={tapTarget ? tapMap : undefined}
          />
        ) : (
          <div className="skeleton absolute inset-0" />
        )}
      </div>

      <div className="ff-safe-top pointer-events-none absolute inset-x-0 top-0 z-20 px-4">
        <div className="flex items-center justify-between">
          <button type="button" aria-label="Menu" className="pointer-events-auto grid h-11 w-11 place-items-center rounded-full bg-white shadow-[0_6px_20px_-6px_rgba(0,0,0,0.35)]">
            <Menu size={20} />
          </button>
          <DemoPill />
          <span className="pointer-events-auto rounded-full shadow-[0_6px_20px_-6px_rgba(0,0,0,0.35)]"><Avatar name={RIDER} size={44} /></span>
        </div>
        <div className="mt-3 space-y-2">
          <PausedBanner session={session} />
          {notice && (
            <div key={notice.k} role="status" className="animate-fade-in rounded-2xl bg-neutral-950 px-4 py-3 text-[13.5px] font-medium text-white shadow-[0_12px_30px_-10px_rgba(0,0,0,0.55)]">
              {notice.text}
            </div>
          )}
        </div>
      </div>

      {(phase !== 'search' || pinMode) && (
        <div ref={sheetRef} className="absolute inset-x-0 bottom-0 z-20 rounded-t-[28px] bg-white px-5 pb-9 pt-2.5 shadow-[0_-12px_40px_-14px_rgba(0,0,0,0.28)] transition-[min-height] duration-300">
          <div className="mx-auto mb-3.5 h-1.5 w-10 rounded-full bg-neutral-200" />
          {sheet}
        </div>
      )}

      {phase === 'search' && !pinMode && geo.data && (
        <PlaceSearch
          geo={geo.data} city={session?.city} cityName={session?.city_name}
          pickup={pickup} dropoff={dropoff} field={field} onField={setField}
          onPick={pick} onBack={() => { setPinMode(false); setPhase(dropoff && pickup ? 'quote' : 'home'); }}
          onChooseOnMap={() => setPinMode(true)}
        />
      )}

      <Overlay open={whyOpen && ride?.decision_id != null} onClose={() => setWhyOpen(false)} label="Why this driver">
        {ride?.decision_id != null && (
          <DecisionLoader id={ride.decision_id} currency={currency} fallbackName={ride?.driver?.name} onClose={() => setWhyOpen(false)} />
        )}
      </Overlay>

      <LoadingOverlay session={session} />
    </PhoneFrame>
  );
}
