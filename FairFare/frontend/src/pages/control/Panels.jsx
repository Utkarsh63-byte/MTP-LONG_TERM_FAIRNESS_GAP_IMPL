import { useMemo } from 'react';
import {
  Ban, Check, CircleCheck, CircleDot, CircleStop, Flag, Hourglass, MoveRight, Navigation, Radio, Sparkles, X, Zap,
} from 'lucide-react';
import { LineChart } from '../../charts/LineChart';
import { ScatterPlot } from '../../charts/ScatterPlot';
import {
  GROUPS, TONE_COLOR, fmtHours, fmtMin, fmtMoneyCompact, fmtNumber, fmtPct, fmtRate, fmtRatio, fmtSig,
  firstName, groupColor, ratioTone, splitClock,
} from '../../lib/format';
import { Skeleton } from '../../components/Skeleton';

export function Panel({ title, right, children, className = '' }) {
  return (
    <section className={`rounded-2xl bg-ink-2 p-4 ring-1 ring-white/[0.06] ${className}`}>
      {(title || right) && (
        <div className="mb-3 flex items-center justify-between gap-3">
          <h3 className="text-[12px] font-semibold uppercase tracking-[0.1em] text-white/50">{title}</h3>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

/**
 * A KPI: label (uppercase), an optional plain-case qualifier, then the number and a
 * sub line pinned to the bottom, so the numbers of two tiles in a row line up.
 */
function Tile({ label, note, value, sub, tone, children, className = '', testId }) {
  return (
    <div data-testid={testId} className={`flex flex-col rounded-2xl bg-ink-2 px-4 py-3.5 ring-1 ring-white/[0.06] ${className}`}>
      <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-white/45">
        {label}
        {note && <>{' '}<span className="block pt-0.5 text-[11.5px] font-medium normal-case leading-snug tracking-normal text-white/40">{note}</span></>}
      </div>
      <div data-testid="kpi-figure" className="mt-auto pt-2">
        <div className="flex items-end justify-between gap-3">
          <div className="text-[26px] font-bold leading-none tracking-tight tabular" style={tone ? { color: tone } : undefined}>{value}</div>
          {children}
        </div>
        {sub && <div className="mt-1.5 text-[12px] text-white/50 tabular">{sub}</div>}
      </div>
    </div>
  );
}

/** One of the two per-hour ratios: its name, the ratio and the two group averages it divides. */
function RatioHalf({ testId, name, title, ratio, ft, pt, tone, currency }) {
  return (
    <div data-testid={testId} title={title} className="min-w-0">
      <div className="text-[12px] font-semibold text-white/75">{name}</div>
      <div className="mt-1 text-[28px] font-bold leading-none tracking-tight tabular" style={tone ? { color: tone } : undefined}>{fmtRatio(ratio)}</div>
      <div className="mt-1.5 truncate text-[11.5px] text-white/50 tabular">FT {fmtRate(ft, currency)} · PT {fmtRate(pt, currency)}</div>
    </div>
  );
}

export function KpiGrid({ metrics, currency }) {
  if (!metrics) {
    return (
      <div className="grid grid-cols-2 gap-2.5">
        <Skeleton dark className="col-span-2 h-[132px]" rounded="rounded-2xl" />
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} dark className="h-[104px]" rounded="rounded-2xl" />)}
        <Skeleton dark className="col-span-2 h-[76px]" rounded="rounded-2xl" />
      </div>
    );
  }
  const m = metrics;
  const tone = TONE_COLOR[ratioTone(m.rate_ratio)];
  const busyShare = m.online ? m.busy / m.online : 0;
  return (
    <div className="grid grid-cols-2 gap-2.5">
      <div data-testid="kpi-ratio" className="col-span-2 rounded-2xl bg-ink-2 px-4 py-3.5 ring-1 ring-white/[0.06]">
        <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-white/45">Per hour, part-time ÷ full-time</div>
        <div className="mt-2.5 grid grid-cols-2 gap-4">
          <RatioHalf testId="kpi-value" name="Value" tone={tone} ratio={m.rate_ratio} ft={m.rate_ft} pt={m.rate_pt} currency={currency}
            title="Value: what each trip is worth minus the empty drive to the pickup. The thesis measure the rule balances." />
          <RatioHalf testId="kpi-pay" name="Take-home pay" ratio={m.pay_ratio} ft={m.pay_ft} pt={m.pay_pt} currency={currency}
            title="Take-home pay: the drivers' share of the fares." />
        </div>
        <div className="mt-2 text-[12px] text-white/50">1.00 = equal</div>
      </div>
      <Tile testId="kpi-between" label="Between-group variance" note="of value per hour (thesis measure)" value={fmtSig(m.rate_between)} sub={`within groups ${fmtSig(m.rate_within)}`} />
      <Tile label="Service rate" note="served ÷ (served + expired)" value={fmtPct(m.service_rate)} sub={`${fmtNumber(m.served)} served · ${fmtNumber(m.expired)} expired`} />
      <Tile label="Average wait" note="request to pickup, last hour" value={fmtMin(m.avg_wait_min)} sub={`${fmtNumber(m.waiting)} waiting now`} />
      <Tile testId="kpi-total" label="Total value" note="trip worth minus empty drives" value={fmtMoneyCompact(m.total_value, currency)} sub="all trips so far this week" />
      <div className="col-span-2 rounded-2xl bg-ink-2 px-4 py-3.5 ring-1 ring-white/[0.06]">
        <div className="flex items-baseline justify-between">
          <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-white/45">Online</div>
          <div className="text-[12px] text-white/50 tabular">
            <span className="font-semibold text-white">{m.busy}</span> busy · <span className="font-semibold text-white">{m.idle_now}</span> idle
          </div>
        </div>
        <div className="mt-1 flex items-center gap-3">
          <div className="text-[26px] font-bold leading-none tracking-tight tabular">{m.online}</div>
          <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-white/[0.07]">
            <div className="h-full rounded-full bg-accent transition-[width] duration-700" style={{ width: `${busyShare * 100}%` }} />
          </div>
        </div>
      </div>
    </div>
  );
}

const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
/** Weekday label for a day index of the week, from the session clock ("Fri 18:04") and t. */
export function dayLabeller(session) {
  const cur = DAY_NAMES.indexOf(splitClock(session?.clock).day);
  const dayNow = Math.floor((session?.t ?? 0) / 86400);
  return (k) => (cur < 0 ? `Day ${k + 1}` : DAY_NAMES[(((cur - dayNow + k) % 7) + 7) % 7]);
}

export function RatioChart({ metrics, session }) {
  const hist = metrics?.history ?? [];
  const label = dayLabeller(session);
  const series = useMemo(() => [{ id: 'ratio', color: '#10B981', points: hist.map((h) => [h[0] / 3600, h[1]]) }], [hist]);
  const xMax = hist.length ? hist[hist.length - 1][0] / 3600 : 24;
  const ticks = [];
  for (let d = 0; d * 24 <= xMax; d += 1) ticks.push(d * 24);
  const last = hist.length ? hist[hist.length - 1][1] : null;
  return (
    <Panel title="Value per hour, PT ÷ FT, over the week" right={<span className="text-[12px] font-semibold tabular" style={{ color: TONE_COLOR[ratioTone(last)] }}>{fmtRatio(last)}</span>}>
      <LineChart
        theme="dark"
        series={series}
        height={150}
        xDomain={[0, Math.max(24, xMax)]}
        xTicks={ticks.length > 1 ? ticks : undefined}
        xFormat={(h) => label(Math.round(h / 24))}
        yFormat={(v) => v.toFixed(2)}
        refY={1}
        refLabel="1.00 = equal"
        area
        title="Value per hour, part-time ÷ full-time, over the week"
        empty="Waiting for the first metrics"
      />
    </Panel>
  );
}

export function EarningsScatter({ metrics, session, labels, currency }) {
  const pts = metrics?.scatter ?? [];
  const personas = new Set(session?.persona_ids ?? []);
  let H = 0;
  let E = 0;
  for (const p of pts) { H += p[0]; E += p[1]; }
  const points = pts.map(([h, e, g, id]) => ({
    id, x: h, y: e, color: groupColor(g), highlight: personas.has(id), label: labels[id] ? firstName(labels[id]) : undefined,
  }));
  return (
    <Panel
      title="Hours online vs value"
      right={(
        <span className="flex items-center gap-2.5 text-[11px] text-white/55">
          {GROUPS.map((g) => <span key={g.id} className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full" style={{ background: g.color }} />{g.short}</span>)}
        </span>
      )}
    >
      <ScatterPlot
        theme="dark"
        points={points}
        height={210}
        smooth
        xLabel="Hours online this week"
        yLabel={`Value so far (${currency})`}
        xFormat={(v) => `${v}`}
        yFormat={(v) => fmtMoneyCompact(v, currency).replace(currency, '')}
        refLine={H > 0 ? { slope: E / H, color: '#9CA3AF' } : null}
        title="Hours online against value so far, one dot per driver"
      />
      <p className="mt-1 text-[11px] leading-snug text-white/40">
        One dot per driver: value = trip worth minus empty drives. Dashed line: the fleet's average value per hour ({fmtRate(H > 0 ? E / H : null, currency)}); dots above it have more value per hour.
      </p>
    </Panel>
  );
}

const KIND_ICON = {
  requested: [CircleDot, '#6B7785'],
  assigned: [Zap, '#10B981'],
  offer: [Radio, '#F59E0B'],
  accepted: [Check, '#10B981'],
  declined: [X, '#FB7185'],
  picked_up: [Navigation, '#60A5FA'],
  completed: [CircleCheck, '#10B981'],
  expired: [Hourglass, '#FB7185'],
  cancelled: [Ban, '#9CA3AF'],
  reposition: [MoveRight, '#22D3EE'],
  reposition_arrived: [Flag, '#10B981'],
  reposition_stopped: [CircleStop, '#F59E0B'],
};

/**
 * Ids of rider-tab rides: a `requested` event that was manual (a request has no
 * driver yet, so `manual` can only come from the ride), or a ride message
 * (the server sends those only for rider-tab rides).
 */
export function riderRideIds(events, rides = {}) {
  const ids = new Set();
  for (const e of events) if (e.kind === 'requested' && e.manual) ids.add(e.ride_id);
  for (const r of Object.values(rides)) if (r?.manual) ids.add(r.id);
  return ids;
}

/** 'rider' for a rider-tab ride, 'driver' when only the driver has a tab open, else null. */
export function feedTag(e, riderRides) {
  if (e.ride_id != null && riderRides?.has(e.ride_id)) return 'rider';
  return e.manual ? 'driver' : null;
}

const TAGS = {
  rider: ['Rider tab', 'bg-accent/15 text-accent'],
  driver: ['Driver tab', 'bg-sky-400/15 text-sky-300'],
};

export function EventFeed({ events, onWhy, max = 60, hideRequests = false, riderRides }) {
  const list = (hideRequests ? events.filter((e) => e.kind !== 'requested') : events).slice(0, max);
  const ids = riderRides ?? riderRideIds(events);
  return (
    <div className="space-y-0.5">
      {list.length === 0 && <div className="py-6 text-center text-[12.5px] text-white/40">Events appear here as the city runs.</div>}
      {list.map((e, i) => {
        const [Icon, color] = KIND_ICON[e.kind] ?? KIND_ICON.requested;
        const tag = TAGS[feedTag(e, ids)];
        return (
          <div key={`${e.t}-${e.kind}-${e.ride_id}-${e.driver_id}-${i}`} className={`group flex items-start gap-2.5 rounded-xl px-2 py-1.5 transition-colors hover:bg-white/[0.04] ${i < 3 ? 'animate-fade-in' : ''}`}>
            <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full" style={{ background: `${color}1f`, color }}>
              <Icon size={13} strokeWidth={2.4} />
            </span>
            <div className="min-w-0 flex-1">
              <div className={`text-[12.5px] leading-snug ${e.kind === 'requested' ? 'text-white/55' : 'text-white/90'}`}>
                {e.text}
                {tag && <span className={`ml-1.5 whitespace-nowrap rounded px-1 py-px text-[9.5px] font-bold uppercase tracking-wide ${tag[1]}`}>{tag[0]}</span>}
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              {e.decision_id != null && (e.kind === 'assigned' || e.kind === 'offer' || e.kind === 'reposition') && (
                <button type="button" onClick={() => onWhy(e)} className="inline-flex items-center gap-1 rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[11px] font-semibold text-white/80 transition hover:bg-white/[0.12] hover:text-white">
                  <Sparkles size={11} />why
                </button>
              )}
              <span className="text-[11px] text-white/35 tabular">{splitClock(e.clock).time}</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function StoryDriversTable({ drivers, currency }) {
  return (
    <div className="flex flex-wrap gap-2">
      {drivers.map((d) => (
        <div key={d.id} className="flex items-center gap-2 rounded-xl bg-white/[0.05] px-2.5 py-1.5 text-[12px] ring-1 ring-white/[0.06]">
          <span className="h-2 w-2 rounded-full" style={{ background: groupColor(d.group) }} />
          <span className="font-semibold">{firstName(d.name)}</span>
          <span className="text-white/55 tabular">{fmtHours(d.hours)} · value {fmtRate(d.rate, currency)}</span>
        </div>
      ))}
    </div>
  );
}
