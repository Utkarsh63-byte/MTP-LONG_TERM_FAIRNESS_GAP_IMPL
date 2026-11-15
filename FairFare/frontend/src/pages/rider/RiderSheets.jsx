import { useRef } from 'react';
import { ArrowRight, Check, Clock, Info, MapPin, MapPinned, Search, Sparkles, Star, TrafficCone, X } from 'lucide-react';
import { Avatar } from '../../components/Avatar';
import { ErrorBox } from '../../components/ErrorBox';
import { Skeleton, Spinner } from '../../components/Skeleton';
import { Stars } from '../../components/Stars';
import { LogoMark } from '../../components/Wordmark';
import { fmtKm, fmtKmLong, fmtMin, fmtMoney, firstName, splitClock } from '../../lib/format';
import { kindIcon } from './PlaceSearch';
import { ridesPerHourText, ruleName, searchingLine } from './logic';

export function addMinutes(clock, minutes) {
  const { time } = splitClock(clock);
  const m = time.match(/^(\d{1,2}):(\d{2})$/);
  if (!m || !Number.isFinite(minutes)) return null;
  const total = (Number(m[1]) * 60 + Number(m[2]) + Math.round(minutes)) % 1440;
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
}

export function greeting(clock) {
  const h = Number(splitClock(clock).time.split(':')[0]);
  if (!Number.isFinite(h)) return 'Hello';
  if (h < 5) return 'Good night';
  if (h < 12) return 'Good morning';
  if (h < 17) return 'Good afternoon';
  return 'Good evening';
}

export function CarArt({ className = '' }) {
  return (
    <svg viewBox="0 0 128 56" className={className} aria-hidden>
      <ellipse cx="64" cy="51" rx="54" ry="3.5" fill="#000" opacity="0.12" />
      <path d="M8 39.5c0-5.2 3.2-8.6 8.4-9.6l15.4-3 11.6-10.4c3-2.7 6.9-4.1 11-4.1h23.3c4.8 0 9.3 2 12.5 5.6l8.4 9.1 11.3 2.1c5.3 1 9.1 5.3 9.1 10.4v3.6c0 2.3-1.9 4.2-4.2 4.2H12.2C9.9 47.4 8 45.5 8 43.2z" fill="#0A0A0A" />
      <path d="M46.6 16.9c2.2-2 5-3.1 8-3.1h9.8v12.1H35.9zM68.6 13.8h9.6c3.6 0 7 1.5 9.4 4.2l6.9 7.9H68.6z" fill="#D7DCE3" />
      <rect x="99" y="31" width="9" height="3.2" rx="1.6" fill="#FDE68A" />
      <circle cx="34" cy="45" r="8.6" fill="#0A0A0A" stroke="#fff" strokeWidth="3" />
      <circle cx="34" cy="45" r="3.2" fill="#9CA3AF" />
      <circle cx="94" cy="45" r="8.6" fill="#0A0A0A" stroke="#fff" strokeWidth="3" />
      <circle cx="94" cy="45" r="3.2" fill="#9CA3AF" />
    </svg>
  );
}

function SheetTitle({ children, sub }) {
  return (
    <div className="mb-4">
      <h2 className="text-[24px] font-bold leading-tight tracking-[-0.02em]">{children}</h2>
      {sub && <p className="mt-0.5 text-[14px] text-neutral-500">{sub}</p>}
    </div>
  );
}

function PrimaryButton({ children, onClick, disabled, busy }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled || busy}
      className="flex h-14 w-full items-center justify-center gap-2 rounded-2xl bg-neutral-950 text-[17px] font-semibold text-white transition active:scale-[0.985] disabled:opacity-60"
    >
      {busy && <Spinner size={18} />}
      {children}
    </button>
  );
}

function SecondaryButton({ children, onClick, icon: Icon }) {
  return (
    <button type="button" onClick={onClick}
      className="flex h-12 w-full items-center justify-center gap-2 rounded-2xl bg-neutral-100 text-[15px] font-semibold text-neutral-900 transition hover:bg-neutral-200 active:scale-[0.985]">
      {Icon && <Icon size={17} />}
      {children}
    </button>
  );
}

function TripLine({ from, to }) {
  return (
    <div className="flex gap-3">
      <div className="flex w-3 flex-col items-center pt-1.5">
        <span className="h-2 w-2 rounded-full bg-neutral-950" />
        <span className="my-1 w-px flex-1 bg-neutral-300" />
        <span className="mb-1.5 h-2 w-2 bg-neutral-950" />
      </div>
      <div className="min-w-0 flex-1 space-y-2.5 text-[14.5px]">
        <div className="truncate font-medium">{from}</div>
        <div className="truncate font-medium">{to}</div>
      </div>
    </div>
  );
}

export function HomeSheet({ clock, pickup, suggestions, nearby, onWhereTo, onPick, onEditPickup }) {
  return (
    <div className="animate-fade-in">
      <div className="mb-3 text-[14px] font-medium text-neutral-500">{greeting(clock)}, Asha</div>
      <button
        type="button"
        onClick={onWhereTo}
        className="flex h-14 w-full items-center gap-3 rounded-2xl bg-neutral-100 px-4 text-left transition hover:bg-neutral-200/70"
      >
        <Search size={21} strokeWidth={2.4} />
        <span className="flex-1 text-[19px] font-semibold tracking-tight">Where to?</span>
        <span className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1.5 text-[13px] font-semibold shadow-sm">
          <Clock size={14} /> Now
        </span>
      </button>
      {suggestions.length > 0 && (
        <section aria-label="Popular from here at this hour" className="mt-3">
          <h3 className="text-[12px] font-semibold uppercase tracking-wider text-neutral-400">Popular from here at this hour</h3>
          <ul className="mt-0.5">
            {suggestions.map((s) => {
              const Icon = kindIcon(s.kind);
              return (
                <li key={s.name}>
                  <button type="button" onClick={() => onPick(s)} className="flex w-full items-center gap-3.5 py-2 text-left">
                    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-neutral-100" aria-hidden><Icon size={18} /></span>
                    <span className="min-w-0 flex-1 border-b border-neutral-100 pb-2 pt-1">
                      <span className="block truncate text-[15px] font-semibold">{s.name}</span>
                      <span className="block text-[12.5px] text-neutral-500 tabular">{ridesPerHourText(s.rides_per_hour)}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}
      <button type="button" onClick={onEditPickup} className="mt-3 flex w-full items-center gap-2 text-[13px] text-neutral-500">
        <MapPin size={14} className="text-neutral-950" />
        Pickup at <span className="font-semibold text-neutral-900">{pickup?.name ?? '…'}</span>
        <span className="ml-auto font-semibold text-neutral-900 underline decoration-neutral-300 underline-offset-2">Change</span>
      </button>
      {nearby && (
        <div className="mt-2 flex items-start gap-2 text-[12.5px] leading-snug text-neutral-500">
          <span className="relative mt-[5px] flex h-2 w-2 shrink-0">
            <span className="absolute inset-0 animate-ping rounded-full bg-accent/50" />
            <span className="relative h-2 w-2 rounded-full bg-accent" />
          </span>
          <span className="min-w-0 tabular" data-testid="nearby-line">{nearby}</span>
        </div>
      )}
    </div>
  );
}

/** Search phase, "Choose on the map": the map takes a tap for the field being edited. */
export function PinSheet({ field, cityName, onBack }) {
  const pickup = field === 'pickup';
  const area = `FairFare's ${cityName || 'service'} area`;
  return (
    <div className="animate-fade-in">
      <div className="flex items-start gap-3">
        <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-neutral-950 text-white"><MapPinned size={20} /></span>
        <div className="min-w-0">
          <h2 className="text-[20px] font-bold leading-tight tracking-tight">Set your {pickup ? 'pickup' : 'drop-off'} on the map</h2>
          <p className="mt-0.5 text-[13.5px] text-neutral-500">
            {pickup ? `Tap a spot inside ${area} to drop the pin.` : `Tap a spot to drop the pin. Drop-offs can also be outside ${area}.`}
          </p>
        </div>
      </div>
      <div className="mt-4"><SecondaryButton onClick={onBack} icon={Search}>Search instead</SecondaryButton></div>
    </div>
  );
}

/** "Your driver is chosen by FairFare (hours-aware fairness)" with a link to how that rule works. */
function ChosenBy({ algorithm, name, learnHref }) {
  if (!name) return null;
  return (
    <div className="mt-3 flex items-center gap-2 text-[12.5px] text-neutral-500">
      <Sparkles size={13} className="shrink-0 text-accent-600" />
      <span className="min-w-0 flex-1 leading-snug">Your driver is chosen by {name}</span>
      {learnHref && (
        <a href={`${learnHref}#algo-${algorithm}`} target="_blank" rel="noopener noreferrer"
          aria-label={`How ${name} chooses a driver (opens Learn in a new tab)`}
          className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-neutral-100 text-neutral-700 transition hover:bg-neutral-200">
          <Info size={14} />
        </a>
      )}
    </div>
  );
}

export function QuoteSheet({ pickup, dropoff, quote, loading, error, onRetry, onRequest, requesting, requestError, onEdit, currency, clock, cityName, algorithm, algorithmName, learnHref }) {
  const traffic = quote && quote.traffic_factor > 1.15;
  const outside = quote && Number.isFinite(quote.dropoff_outside_km) && quote.dropoff_outside_km > 0 ? quote.dropoff_outside_km : null;
  // the drop-off time only when a free driver is in reach (pickup time + trip time from now)
  const arrive = quote?.pickup_eta_min != null ? addMinutes(clock, quote.pickup_eta_min + quote.duration_min) : null;
  return (
    <div className="animate-fade-in">
      <button type="button" onClick={onEdit} className="mb-4 w-full rounded-2xl bg-neutral-50 px-4 py-3 text-left ring-1 ring-neutral-200/70">
        <TripLine from={pickup?.name} to={dropoff?.name} />
      </button>
      {error ? (
        <ErrorBox error={error} onRetry={onRetry} title="Could not price this trip" />
      ) : loading || !quote ? (
        <div className="flex items-center gap-4 rounded-2xl p-3 ring-2 ring-neutral-950">
          <Skeleton className="h-12 w-20" />
          <div className="flex-1 space-y-2"><Skeleton className="h-4 w-24" /><Skeleton className="h-3 w-36" /></div>
          <Skeleton className="h-6 w-16" />
        </div>
      ) : (
        <div className="flex items-center gap-3 rounded-2xl p-3 pl-2 ring-2 ring-neutral-950">
          <CarArt className="h-11 w-[68px] shrink-0" />
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2">
              <div className="text-[17px] font-bold tracking-tight">FairFare</div>
              <div data-testid="quote-fare" className="text-[19px] font-bold tabular tracking-tight">{fmtMoney(quote.fare, quote.currency || currency)}</div>
            </div>
            <div className="truncate text-[13px] text-neutral-600 tabular">
              {quote.pickup_eta_min != null ? `Nearest free driver ${fmtMin(quote.pickup_eta_min)} away` : 'No free driver within reach right now'}
            </div>
            <div className="truncate text-[12.5px] text-neutral-500 tabular">{`${fmtKm(quote.distance_km)} · ${fmtMin(quote.duration_min)} trip`}</div>
            {arrive && <div className="truncate text-[12.5px] text-neutral-500 tabular">{`Drop-off about ${arrive}`}</div>}
          </div>
        </div>
      )}
      {quote && <ChosenBy algorithm={algorithm} name={algorithmName} learnHref={learnHref} />}
      {outside != null && (
        <div className="mt-3 flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2 text-[12.5px] font-medium leading-snug text-amber-900 ring-1 ring-amber-200">
          <MapPinned size={15} className="mt-px shrink-0" />
          <span className="tabular">Drop-off {fmtKmLong(outside)} outside FairFare's {cityName || 'service'} area: the fare covers the drive there</span>
        </div>
      )}
      {traffic && (
        <div className="mt-3 flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-2 text-[12.5px] font-medium text-amber-900 ring-1 ring-amber-200">
          <TrafficCone size={15} /> Heavy traffic: trips take ×{quote.traffic_factor.toFixed(2)} as long as usual
        </div>
      )}
      <div className="mt-4">
        {requestError && <ErrorBox className="mb-3" error={requestError} title="Could not request the ride" />}
        <PrimaryButton onClick={onRequest} disabled={!quote} busy={requesting}>Request FairFare</PrimaryButton>
      </div>
    </div>
  );
}

function Radar() {
  return (
    <div className="relative mx-auto mb-4 grid h-24 w-24 place-items-center">
      <span className="absolute inset-3 rounded-full bg-accent/10" />
      {[0, 0.8, 1.6].map((d) => (
        <span key={d} className="absolute inset-0 animate-radar rounded-full border-2 border-accent/70" style={{ animationDelay: `${d}s` }} />
      ))}
      <span className="relative grid h-14 w-14 place-items-center rounded-full bg-white shadow-lg ring-1 ring-black/5">
        <LogoMark size={30} />
      </span>
    </div>
  );
}

export function SearchingSheet({ ride, onCancel, currency, session }) {
  const offered = ride.status === 'offered';
  const seconds = session?.offer_timeout_s;
  return (
    <div className="animate-fade-in text-center">
      <Radar />
      <h2 className="text-[22px] font-bold tracking-tight">{offered ? 'A driver is looking at your request' : 'Finding your driver'}</h2>
      <p className="mx-auto mt-1 max-w-[320px] text-[14px] leading-snug text-neutral-500">
        {offered
          ? `${Number.isFinite(seconds) ? `They have ${seconds} seconds to accept` : 'They can accept or decline'}; if they do not, ${ruleName(session)} chooses again.`
          : searchingLine(ride, session)}
      </p>
      <div className="mx-auto mt-4 h-1 w-40 overflow-hidden rounded-full bg-neutral-100">
        <div className="h-full w-1/3 animate-[ff-indeterminate_1.4s_ease-in-out_infinite] rounded-full bg-neutral-950" />
      </div>
      <div className="mt-5 rounded-2xl bg-neutral-50 px-4 py-3 text-left ring-1 ring-neutral-200/70">
        <div className="flex items-center justify-between gap-3">
          <TripLine from={ride.pickup?.name} to={ride.dropoff?.name} />
          <span className="text-[16px] font-bold tabular">{fmtMoney(ride.fare, ride.currency || currency)}</span>
        </div>
      </div>
      <div className="mt-4"><SecondaryButton onClick={onCancel} icon={X}>Cancel request</SecondaryButton></div>
    </div>
  );
}

function DriverCard({ driver }) {
  return (
    <div className="flex items-center gap-3">
      <Avatar name={driver.name} size={52} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-[17px] font-bold leading-tight tracking-tight">{driver.name}</div>
        <div className="mt-0.5 flex items-center gap-1 text-[13px] text-neutral-500">
          <Star size={12} fill="#0A0A0A" color="#0A0A0A" />
          <span className="font-semibold text-neutral-900 tabular">{driver.rating?.toFixed(2)}</span>
        </div>
      </div>
      <div className="min-w-0 max-w-[48%] text-right">
        <div className="inline-block rounded-lg bg-neutral-100 px-2 py-1 font-mono text-[12.5px] font-bold tracking-wider ring-1 ring-neutral-200">{driver.plate}</div>
        <div className="mt-1 truncate text-[12px] text-neutral-500">{driver.colour} {driver.car}</div>
      </div>
    </div>
  );
}

function useProgress(key, eta) {
  // share of the leg already done, from the largest ETA seen for this leg
  const ref = useRef({ key: null, max: 0 });
  if (ref.current.key !== key) ref.current = { key, max: 0 };
  if (Number.isFinite(eta)) ref.current.max = Math.max(ref.current.max, eta);
  if (!Number.isFinite(eta) || ref.current.max <= 0) return 0;
  return Math.min(1, Math.max(0, 1 - eta / ref.current.max));
}

function Progress({ value }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-neutral-100">
      <div className="h-full rounded-full bg-neutral-950 transition-[width] duration-700 ease-out" style={{ width: `${Math.max(4, value * 100)}%` }} />
    </div>
  );
}

export function ArrivingSheet({ ride, onWhy, onCancel }) {
  const eta = ride.eta_min;
  const p = useProgress(`a${ride.id}`, eta);
  return (
    <div className="animate-fade-in">
      <div className="mb-4 flex items-end justify-between gap-3">
        <div>
          <div className="text-[13px] font-medium text-neutral-500">Meet at {ride.pickup?.name}</div>
          <h2 className="text-[26px] font-bold leading-tight tracking-[-0.02em]">
            {eta == null ? 'On the way' : eta < 1 ? 'Arriving now' : <>Arriving in <span className="tabular">{Math.ceil(eta)}</span> min</>}
          </h2>
        </div>
      </div>
      <Progress value={p} />
      <div className="mt-5"><DriverCard driver={ride.driver} /></div>
      <div className="mt-5 space-y-2">
        <SecondaryButton onClick={onWhy} icon={Sparkles}>Why this driver?</SecondaryButton>
        <button type="button" onClick={onCancel} className="h-10 w-full text-[14px] font-semibold text-neutral-500 hover:text-neutral-900">Cancel ride</button>
      </div>
    </div>
  );
}

export function OnTripSheet({ ride, clock, onWhy }) {
  const eta = ride.eta_min;
  const p = useProgress(`t${ride.id}`, eta);
  const arrive = addMinutes(clock, eta ?? 0);
  return (
    <div className="animate-fade-in">
      <div className="text-[13px] font-medium text-neutral-500">On the way to</div>
      <h2 className="truncate text-[24px] font-bold leading-tight tracking-[-0.02em]">{ride.dropoff?.name}</h2>
      <div className="mt-1 text-[14px] text-neutral-500 tabular">
        {eta != null ? `${fmtMin(eta)} left${arrive ? ` · arrive ${arrive}` : ''}` : '…'}
      </div>
      <div className="mt-4"><Progress value={p} /></div>
      <div className="mt-5"><DriverCard driver={ride.driver} /></div>
      <div className="mt-5"><SecondaryButton onClick={onWhy} icon={Sparkles}>Why this driver?</SecondaryButton></div>
    </div>
  );
}

export function DoneSheet({ ride, rating, onRate, onDone, currency }) {
  return (
    <div className="animate-pop text-center">
      <div className="mx-auto mb-3 grid h-14 w-14 place-items-center rounded-full bg-accent text-white shadow-[0_10px_30px_-10px_rgba(16,185,129,0.8)]">
        <Check size={28} strokeWidth={3} />
      </div>
      <h2 className="text-[24px] font-bold tracking-tight">You have arrived</h2>
      <p className="text-[14px] text-neutral-500">{ride.dropoff?.name}</p>
      <div className="mt-4 text-[34px] font-extrabold tracking-tight tabular">{fmtMoney(ride.fare, ride.currency || currency)}</div>
      <div className="text-[13px] text-neutral-500 tabular">{fmtKm(ride.distance_km)} · {fmtMin(ride.duration_min)}</div>
      <div className="mt-5 rounded-2xl bg-neutral-50 px-4 py-4 ring-1 ring-neutral-200/70">
        <div className="mb-2 text-[14px] font-semibold">How was your ride with {firstName(ride.driver?.name)}?</div>
        <Stars value={rating} onChange={onRate} />
        {rating > 0 && <div className="mt-2 text-[12.5px] text-neutral-500">You rated this ride {rating} {rating === 1 ? 'star' : 'stars'}</div>}
      </div>
      <div className="mt-4"><PrimaryButton onClick={onDone}>Done</PrimaryButton></div>
    </div>
  );
}

export function EndedSheet({ ride, onRetry, onHome }) {
  const expired = ride.status === 'expired';
  return (
    <div className="animate-fade-in text-center">
      <div className="mx-auto mb-3 grid h-14 w-14 place-items-center rounded-full bg-neutral-100"><X size={26} /></div>
      <h2 className="text-[22px] font-bold tracking-tight">{expired ? 'No driver reached you in time' : 'Ride cancelled'}</h2>
      <p className="mt-1 text-[14px] text-neutral-500">
        {expired ? 'No driver could reach your pickup before the request timed out. Try again in a moment.' : 'You will not be charged.'}
      </p>
      <div className="mt-5 space-y-2">
        <PrimaryButton onClick={onRetry}>Try again <ArrowRight size={18} /></PrimaryButton>
        <button type="button" onClick={onHome} className="h-10 w-full text-[14px] font-semibold text-neutral-500 hover:text-neutral-900">Back</button>
      </div>
    </div>
  );
}
