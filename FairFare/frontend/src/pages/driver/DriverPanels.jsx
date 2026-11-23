import { useRef } from 'react';
import { Car, Clock3, MapPin, Navigation, Power, TrafficCone, Wallet } from 'lucide-react';
import { CountdownRing } from '../../components/CountdownRing';
import { BarChart } from '../../charts/BarChart';
import { fmtHours, fmtKm, fmtMin, fmtMoney, fmtPct, fmtRate, groupColor, groupName, firstName, plural } from '../../lib/format';

export function RateCompare({ me, currency }) {
  const rows = [
    { id: 'me', label: `You (${firstName(me.name)})`, value: me.week.rate, color: '#0A0A0A', highlight: true },
    { id: 'ft', label: 'Full-time average', value: me.fleet.rate_ft, color: groupColor(0) },
    { id: 'pt', label: 'Part-time average', value: me.fleet.rate_pt, color: groupColor(1) },
    { id: 'all', label: 'All drivers', value: me.fleet.rate_avg, color: '#A3A3A3' },
  ];
  return <BarChart rows={rows} format={(v) => fmtRate(v, currency)} labelWidth="46%" />;
}

function Stat({ label, value, sub }) {
  return (
    <div className="rounded-2xl bg-neutral-50 px-3.5 py-3 ring-1 ring-neutral-200/60">
      <div className="text-[11.5px] font-semibold uppercase tracking-wide text-neutral-400">{label}</div>
      <div className="mt-0.5 text-[19px] font-bold tracking-tight tabular">{value}</div>
      {sub && <div className="text-[12px] text-neutral-500 tabular">{sub}</div>}
    </div>
  );
}

export function OfflineSheet({ me, currency }) {
  return (
    <div className="animate-fade-in">
      <div className="flex items-center gap-2">
        <span className="h-2.5 w-2.5 rounded-full bg-neutral-300" />
        <h2 className="text-[22px] font-bold tracking-tight">You are offline</h2>
      </div>
      <p className="mt-1 text-[14px] leading-snug text-neutral-500">{me.persona}</p>
      <div className="mt-4 grid grid-cols-3 gap-2">
        <Stat label="Online this week" value={fmtHours(me.week.hours)} sub={`of ${fmtHours(me.week.scheduled_hours)} planned`} />
        <Stat label="Pay this week" value={fmtMoney(me.week.earnings, currency)} sub={plural(me.week.trips, 'trip')} />
        <Stat label="Pay per hour" value={fmtRate(me.week.rate, currency)} />
      </div>
    </div>
  );
}

export function IdleSheet({ me, currency }) {
  return (
    <div className="animate-fade-in">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="relative flex h-2.5 w-2.5"><span className="absolute inset-0 animate-ping rounded-full bg-accent/60" /><span className="relative h-2.5 w-2.5 rounded-full bg-accent" /></span>
          <h2 className="text-[22px] font-bold tracking-tight">You are online</h2>
        </div>
        <span className="text-[12.5px] font-medium text-neutral-500">Waiting for a trip offer</span>
      </div>
      <div className="mt-2 h-1 w-full overflow-hidden rounded-full bg-neutral-100">
        <div className="h-full w-1/4 animate-[ff-indeterminate_1.6s_ease-in-out_infinite] rounded-full bg-accent" />
      </div>
      <div className="mt-4 grid grid-cols-2 gap-2">
        <Stat label="Pay today" value={fmtMoney(me.today.earnings, currency)} sub={`${plural(me.today.trips, 'trip')} · ${fmtHours(me.today.hours)} online`} />
        <Stat label="Pay this week" value={fmtMoney(me.week.earnings, currency)} sub={`${fmtHours(me.week.hours)} online`} />
      </div>
      <div className="mt-4">
        <div className="mb-2 flex items-baseline justify-between">
          <span className="text-[13px] font-semibold">Pay per hour this week</span>
          <span className="text-[11.5px] text-neutral-400">you and the fleet averages</span>
        </div>
        <RateCompare me={me} currency={currency} />
      </div>
    </div>
  );
}

/** The app is moving this driver to a zone where rides are more likely (repositioning). */
export function RepositionSheet({ me }) {
  const r = me.reposition;
  return (
    <div data-testid="reposition-sheet" className="animate-fade-in">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full bg-cyan-400 ring-4 ring-cyan-400/20" />
          <h2 className="text-[22px] font-bold tracking-tight">Heading to {r.to_name}</h2>
        </div>
        <span className="text-[12.5px] font-medium text-neutral-500 tabular">{fmtMin(r.eta_min)} left</span>
      </div>
      <div className="mt-1 text-[13px] text-neutral-500 tabular">From {r.from_name} · {fmtKm(r.km)} · about {fmtMin(r.minutes)} · still taking rides</div>
      <p className="mt-3 rounded-2xl bg-neutral-50 p-3 text-[13px] leading-snug text-neutral-700 ring-1 ring-neutral-100">{r.reason}</p>
    </div>
  );
}

function Place({ kind, name, detail }) {
  return (
    <div className="flex items-start gap-3">
      <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 bg-neutral-950 ${kind === 'pickup' ? 'rounded-full' : ''}`} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-[16px] font-semibold">{name}</div>
        <div className="text-[13px] text-neutral-500 tabular">{detail}</div>
      </div>
    </div>
  );
}

/**
 * "75% of the $7.02 fare": how the pay on the offer card comes from the rider's fare.
 * Null when the server does not say the share.
 */
export function payShareLine(offer, currency) {
  if (!Number.isFinite(offer?.driver_share) || !Number.isFinite(offer?.fare)) return null;
  return `${fmtPct(offer.driver_share)} of the ${fmtMoney(offer.fare, currency)} fare`;
}

export function OfferCard({ offer, secondsLeft, total, currency, onAccept, onDecline, busy }) {
  const traffic = offer.traffic_factor > 1.15;
  const share = payShareLine(offer, currency);
  return (
    <div className="animate-slide-up">
      {/* slides up, then a short shake so the offer is not missed; the green ring keeps pulsing */}
      <div key={offer.id} data-testid="offer-card" className="animate-attention">
      <div className="rounded-[28px] bg-white p-5 shadow-[0_-12px_50px_-10px_rgba(0,0,0,0.45)] ring-1 ring-black/5 animate-pulse-ring">
        <div className="flex items-center gap-4">
          <CountdownRing seconds={secondsLeft} total={total} size={66} />
          <div className="min-w-0 flex-1">
            <div className="text-[12.5px] font-semibold uppercase tracking-wider text-accent-600">New trip request</div>
            <div className="text-[13px] text-neutral-500">You earn</div>
            {/* the driver's pay (share of the fare); the rule's score is in "Why this driver?" */}
            <div data-testid="offer-pay" className="text-[32px] font-extrabold leading-none tracking-tight tabular">{fmtMoney(offer.earn, currency)}</div>
            {share && <div className="mt-1 text-[12px] leading-snug text-neutral-500 tabular">{share}</div>}
          </div>
        </div>
        <div className="mt-4 space-y-3 rounded-2xl bg-neutral-50 p-3.5 ring-1 ring-neutral-200/60">
          <Place kind="pickup" name={offer.pickup?.name ?? 'Pickup'} detail={`${fmtKm(offer.pickup_km)} · ${fmtMin(offer.pickup_min)} away · unpaid`} />
          <Place kind="dropoff" name={offer.dropoff?.name ?? 'Drop-off'} detail={`${fmtKm(offer.trip_km)} · ${fmtMin(offer.trip_min)} trip`} />
        </div>
        {traffic && (
          <div className="mt-3 flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-2 text-[12.5px] font-medium text-amber-900 ring-1 ring-amber-200">
            <TrafficCone size={15} /> Heavy traffic (×{offer.traffic_factor.toFixed(2)})
          </div>
        )}
        <div className="mt-4 grid grid-cols-[1fr_1.6fr] gap-2.5">
          <button type="button" onClick={onDecline} disabled={busy}
            className="h-14 rounded-2xl bg-neutral-100 text-[16px] font-semibold transition hover:bg-neutral-200 active:scale-[0.98] disabled:opacity-60">Decline</button>
          <button type="button" onClick={onAccept} disabled={busy}
            className="h-14 rounded-2xl bg-neutral-950 text-[17px] font-bold text-white transition active:scale-[0.98] disabled:opacity-60">Accept</button>
        </div>
      </div>
      </div>
    </div>
  );
}

/** Share of the current leg done, from the largest ETA seen for that leg. */
function useLegProgress(key, eta) {
  const ref = useRef({ key: null, max: 0 });
  if (ref.current.key !== key) ref.current = { key, max: 0 };
  if (Number.isFinite(eta)) ref.current.max = Math.max(ref.current.max, eta);
  if (!Number.isFinite(eta) || ref.current.max <= 0) return null;
  return Math.min(1, Math.max(0, 1 - eta / ref.current.max));
}

export function TripSheet({ me, currency }) {
  const ride = me.ride;
  const toPickup = me.status === 'to_pickup';
  const place = toPickup ? ride?.pickup : ride?.dropoff;
  const p = useLegProgress(`${ride?.id}:${me.status}`, ride?.eta_min);
  return (
    <div className="animate-fade-in">
      <div className="flex items-start gap-3">
        <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-neutral-950 text-white">
          {toPickup ? <Navigation size={20} /> : <Car size={20} />}
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-[13px] font-medium text-neutral-500">
            {toPickup ? `Pick up ${ride?.rider_name || 'your rider'}` : `Drop off ${ride?.rider_name || 'your rider'}`}
          </div>
          <h2 className="truncate text-[22px] font-bold leading-tight tracking-tight">{place?.name ?? '…'}</h2>
        </div>
        <div className="text-right">
          <div className="text-[22px] font-bold leading-tight tabular">{ride?.eta_min != null ? Math.max(1, Math.ceil(ride.eta_min)) : '–'}</div>
          <div className="text-[11.5px] text-neutral-500">min</div>
        </div>
      </div>
      <div className="mt-4 h-1.5 w-full overflow-hidden rounded-full bg-neutral-100">
        {p == null
          ? <div className="h-full w-1/4 animate-[ff-indeterminate_1.6s_ease-in-out_infinite] rounded-full bg-neutral-950" />
          : <div className="h-full rounded-full bg-neutral-950 transition-[width] duration-700" style={{ width: `${Math.max(4, p * 100)}%` }} />}
      </div>
      <div className="mt-4 flex items-center justify-between text-[13px] text-neutral-500">
        <span className="inline-flex items-center gap-1.5"><MapPin size={14} />{toPickup ? 'Heading to pickup' : 'On trip'}</span>
        <span className="inline-flex items-center gap-1.5"><Wallet size={14} />{ride ? fmtMoney(ride.fare, currency) : ''} fare</span>
      </div>
    </div>
  );
}

export function WeekSheet({ me, currency }) {
  return (
    <div>
      <div className="mb-1 text-[12px] font-semibold uppercase tracking-wider text-neutral-400">My week</div>
      <div className="flex items-center gap-2.5">
        <h2 className="text-[24px] font-bold tracking-tight">{me.name}</h2>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-neutral-100 px-2.5 py-1 text-[11.5px] font-semibold text-neutral-700">
          <span className="h-2 w-2 rounded-full" style={{ background: groupColor(me.group) }} />{groupName(me.group)}
        </span>
      </div>
      <p className="mt-0.5 text-[13.5px] leading-snug text-neutral-500">{me.persona}</p>
      <div className="mt-4 grid grid-cols-2 gap-2">
        <Stat label="Hours online" value={fmtHours(me.week.hours)} sub={`planned ${fmtHours(me.week.scheduled_hours)}`} />
        <Stat label="Pay this week" value={fmtMoney(me.week.earnings, currency)} sub={plural(me.week.trips, 'trip')} />
        <Stat label="Pay per hour" value={fmtRate(me.week.rate, currency)} />
        <Stat label="Busy share" value={fmtPct(me.week.busy_share)} sub="of online time on trips" />
      </div>
      <div className="mt-5">
        <div className="mb-2 text-[13px] font-semibold">Your pay per hour against the fleet</div>
        <RateCompare me={me} currency={currency} />
      </div>
      <section aria-label="Recent trips" className="mt-6">
        <div className="mb-1 flex items-baseline justify-between">
          <span className="text-[13px] font-semibold">Recent trips</span>
          {me.recent.length > 0 && <span className="text-[11.5px] text-neutral-400">pay</span>}
        </div>
        {me.recent.length === 0 ? (
          <p className="py-4 text-[13px] text-neutral-500">No finished trips to list yet.</p>
        ) : (
          <ul className="divide-y divide-neutral-100">
            {me.recent.map((r) => (
              <li key={`${r.ride_id}-${r.t}`} className="flex items-center gap-3 py-2.5">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-neutral-100"><Clock3 size={15} /></span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[14px] font-medium">{r.from} → {r.to}</div>
                  <div className="text-[12px] text-neutral-500 tabular">{r.clock} · ride #{r.ride_id}</div>
                </div>
                <span className="text-[14px] font-semibold tabular">{fmtMoney(r.earn, currency)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

export function GoButton({ online, onClick, busy }) {
  if (!online) {
    return (
      <button type="button" onClick={onClick} disabled={busy} aria-label="GO"
        className="grid h-[88px] w-[88px] animate-pulse-ring place-items-center rounded-full bg-neutral-950 text-[26px] font-extrabold tracking-tight text-white shadow-[0_16px_40px_-12px_rgba(0,0,0,0.6)] ring-4 ring-white transition active:scale-95 disabled:opacity-70">
        GO
      </button>
    );
  }
  return (
    <button type="button" onClick={onClick} disabled={busy} aria-label="Go offline"
      className="inline-flex h-12 items-center gap-2 rounded-full bg-white px-4 text-[14px] font-semibold text-neutral-900 shadow-[0_10px_30px_-10px_rgba(0,0,0,0.45)] ring-1 ring-black/5 transition hover:bg-neutral-50 active:scale-95 disabled:opacity-70">
      <Power size={17} className="text-rose-600" />
      Go offline
    </button>
  );
}
