import { useMemo } from 'react';
import { CircleStop, Flag, MoveRight, Sparkles, X } from 'lucide-react';
import { useAsync, useBackend } from '../../api/backend';
import { REPOSITION_EVENTS } from '../../api/contract';
import { fmtMin, fmtMoneyCompact, fmtNumber, fmtPct, groupColor, splitClock } from '../../lib/format';
import { Panel } from './Panels';
import { Spinner } from '../../components/Skeleton';

export const REPO_COLOR = '#22D3EE';

const MODE_HELP = {
  off: 'Free drivers wait where their last trip ended (the thesis setting).',
  rl: 'A learned Q-table decides where each free driver waits: stay, or drive to a nearby zone.',
  dqn: 'A Double DQN (a small neural network, trained offline) decides where each free driver waits: stay, or drive to a nearby zone.',
};

// short button labels; both learned modes are reinforcement learning
const MODE_LABEL = { off: 'Off', rl: 'Q-table', dqn: 'Double DQN' };

/** "table: 40 episodes · 57,010 states" or "network: 40 episodes · 7,431 weights". */
export function modelSummary(model) {
  if (!model) return null;
  if (model.kind === 'dqn') return `network: ${model.episodes} episodes · ${fmtNumber(model.parameters)} weights`;
  return `table: ${model.episodes} episodes · ${fmtNumber(model.states_visited)} states`;
}

const MODEL_TITLE = {
  qtable: 'The learned table: episodes of training on the training week and a forecast week',
  dqn: 'The Double DQN: episodes of training on the training week and a forecast week, and the weights of its network',
};

const KIND = {
  reposition: [MoveRight, REPO_COLOR],
  reposition_arrived: [Flag, '#10B981'],
  reposition_stopped: [CircleStop, '#F59E0B'],
};

function Stat({ label, value, sub, testId }) {
  return (
    <div data-testid={testId} className="rounded-xl bg-white/[0.04] px-3 py-2.5 ring-1 ring-white/[0.05]">
      <div className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-white/45">{label}</div>
      <div className="mt-1 text-[19px] font-bold leading-none tracking-tight tabular">{value}</div>
      {sub && <div className="mt-1 text-[11px] leading-snug text-white/45 tabular">{sub}</div>}
    </div>
  );
}

/** Recent repositioning events (moves started, arrivals, stops), newest first. */
export function repositionEvents(events, max = 14) {
  return events.filter((e) => REPOSITION_EVENTS.includes(e.kind)).slice(0, max);
}

export function RepositionPanel({ session, metrics, events, onControl, busy, isMock, onWhy, currency }) {
  const info = session?.reposition;
  const mode = info?.mode ?? 'off';
  const st = metrics?.reposition;
  const recent = useMemo(() => repositionEvents(events), [events]);
  const model = info?.model;
  const modes = info?.modes ?? [];
  return (
    <Panel
      title="Repositioning"
      right={model ? (
        <span className="text-[11px] text-white/45" title={MODEL_TITLE[model.kind] ?? MODEL_TITLE.qtable}>
          {modelSummary(model)}
        </span>
      ) : null}
    >
      <div data-testid="reposition-panel">
        <div role="radiogroup" aria-label="Repositioning mode" className="grid gap-1 rounded-xl bg-white/[0.06] p-1 ring-1 ring-white/[0.08]"
          style={{ gridTemplateColumns: `repeat(${Math.max(modes.length, 1)}, minmax(0, 1fr))` }}>
          {modes.map((m) => {
            const on = m.id === mode;
            return (
              <button key={m.id} type="button" role="radio" aria-checked={on} disabled={!session || busy || !m.available}
                title={m.available ? MODE_HELP[m.id] ?? m.name : `${m.name}: not trained for this city`}
                onClick={() => onControl('reposition', m.id)}
                className={`rounded-lg px-1.5 py-1.5 text-[12px] font-semibold transition-colors disabled:opacity-40 ${on ? 'bg-white text-ink' : 'text-white/65 hover:text-white'}`}>
                {MODE_LABEL[m.id] ?? m.name}
              </button>
            );
          })}
        </div>
        <p className="mt-2 text-[11.5px] leading-snug text-white/50">{MODE_HELP[mode]}</p>
        {isMock && <p className="mt-1 text-[11.5px] text-amber-200/80">Demo mode moves no cars; start the FairFare server to see repositioning.</p>}

        <div className="mt-3 grid grid-cols-3 gap-2">
          <Stat testId="repo-moving" label="Moving now" value={fmtNumber(st?.moving ?? 0)}
            sub={`${fmtNumber(st?.started ?? 0)} moves started`} />
          <Stat testId="repo-outcomes" label="Arrived" value={fmtNumber(st?.arrived ?? 0)}
            sub={`${fmtNumber(st?.interrupted ?? 0)} cut short by a ride · ${fmtNumber(st?.cancelled ?? 0)} by shift end`} />
          <Stat testId="repo-distance" label="Driven empty" value={`${fmtNumber(st?.km ?? 0, 1)} km`}
            sub={`${fmtNumber((st?.minutes ?? 0) / 60, 1)} h · cost ${fmtMoneyCompact(st?.cost ?? 0, currency)}`} />
          <Stat testId="repo-idle" label="Idle time" value={st?.idle_min_per_hour == null ? '–' : `${fmtNumber(st.idle_min_per_hour, 1)} min`}
            sub="per online hour, waiting (not moving)" />
          <Stat testId="repo-coverage" label="Demand covered" value={st?.coverage_demand == null ? '–' : fmtPct(st.coverage_demand)}
            sub={`forecast demand with a free driver in reach · requests ${st?.coverage_requests == null ? '–' : fmtPct(st.coverage_requests)}`} />
          <Stat testId="repo-pickup" label="Pickup distance" value={st?.avg_pickup_km == null ? '–' : `${fmtNumber(st.avg_pickup_km, 2)} km`}
            sub={`average since the start · ${fmtNumber(st?.stays ?? 0)} stay decisions`} />
        </div>

        <div className="mt-3">
          <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.1em] text-white/45">Latest moves</div>
          {recent.length === 0 && (
            <div className="py-3 text-center text-[12px] text-white/40">
              {mode === 'off' ? 'Turn a mode on to send free drivers where rides are likely.' : 'Moves appear here as free drivers reposition.'}
            </div>
          )}
          <div className="max-h-[230px] space-y-0.5 overflow-y-auto pr-1 no-scrollbar">
            {recent.map((e, i) => {
              const [Icon, color] = KIND[e.kind] ?? KIND.reposition;
              return (
                <div key={`${e.t}-${e.kind}-${e.driver_id}-${i}`} className="flex items-start gap-2 rounded-lg px-1.5 py-1 hover:bg-white/[0.04]">
                  <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full" style={{ background: `${color}22`, color }}>
                    <Icon size={11} strokeWidth={2.4} />
                  </span>
                  <div className="min-w-0 flex-1 text-[12px] leading-snug text-white/85">{e.text}</div>
                  {e.decision_id != null && !isMock && (
                    <button type="button" onClick={() => onWhy(e.decision_id)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[11px] font-semibold text-white/80 hover:bg-white/[0.12]">
                      <Sparkles size={11} />why
                    </button>
                  )}
                  <span className="shrink-0 text-[11px] text-white/35 tabular">{splitClock(e.clock).time}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </Panel>
  );
}

const OUTCOME = {
  moving: 'still driving there', arrived: 'arrived', stayed: 'stayed', ride: 'cut short: a ride was given to them',
  offer: 'cut short: a ride was offered to them', shift: 'stopped: the shift ended', offline: 'stopped: went offline',
};

function fmtQ(x) {
  return x == null ? '–' : x.toFixed(2);
}

/** One repositioning decision: the reason, the state the table saw and every option it weighed. */
export function RepositionDecisionView({ id, currency, onClose }) {
  const backend = useBackend();
  const d = useAsync(() => backend.repositionDecision(id), [backend, id]);
  if (d.loading && !d.data) return <div className="grid h-40 place-items-center"><Spinner size={22} /></div>;
  if (d.error) return <div className="p-5 text-[13px] text-rose-200">{d.error.message}</div>;
  const x = d.data;
  const labels = x.state?.labels ?? {};
  const dqn = x.mode === 'dqn';
  return (
    <div data-testid="reposition-decision" className="flex h-full flex-col text-white">
      <div className="flex items-start justify-between gap-3 border-b border-white/[0.07] px-5 py-4">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-white/45">Repositioning decision · {x.clock}</div>
          <h2 className="mt-1 text-[18px] font-bold tracking-tight">
            <span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full" style={{ background: groupColor(x.group) }} />
            {x.name}: {x.action === 'move' ? `${x.from_name} → ${x.to_name}` : `stays in ${x.from_name}`}
          </h2>
          <div className="mt-1 text-[12px] text-white/50">
            {x.action === 'move' ? `${fmtNumber(x.km, 1)} km · ${fmtMin(x.minutes)} · ` : ''}{OUTCOME[x.outcome] ?? x.outcome}
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded-full p-1.5 text-white/60 hover:bg-white/10 hover:text-white"><X size={18} /></button>
      </div>
      <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
        <p className="text-[13.5px] leading-relaxed text-white/85">{x.reason}</p>
        <div>
          <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.1em] text-white/45">What the policy saw</div>
          <div className="flex flex-wrap gap-1.5 text-[11.5px]">
            {[['Zone', x.state?.zone_name], ['Time', labels.time_block], ['Nearby demand', labels.demand_gap],
              ['Value per hour', labels.rate], ['Busy share', labels.busy], ['Shift left', labels.hours_left]].map(([k, v]) => (
              <span key={k} className="rounded-lg bg-white/[0.06] px-2 py-1 ring-1 ring-white/[0.06]"><span className="text-white/45">{k}</span> {v}</span>
            ))}
          </div>
        </div>
        <div>
          <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.1em] text-white/45">Options</div>
          <table className="w-full text-[12px] tabular">
            <thead className="text-left text-[10.5px] uppercase tracking-wider text-white/40">
              <tr><th className="py-1 font-semibold">Where</th><th className="font-semibold">km</th><th className="font-semibold">min</th>
                <th className="font-semibold" title="Forecast requests an hour near the zone">demand/h</th>
                <th className="font-semibold" title={dqn ? "The network's Q-value (in typical trips)" : 'The learned Q-value (in typical trips)'}>score</th>
                <th className="font-semibold" title={dqn ? 'Visit counts belong to the Q-table; a network has none' : 'How often training tried this option in this state'}>seen</th></tr>
            </thead>
            <tbody>
              {x.options.map((o) => (
                <tr key={`${o.action}-${o.zone}`} className={`border-t border-white/[0.05] ${o.chosen ? 'text-white' : o.feasible ? 'text-white/70' : 'text-white/30'}`}
                  style={o.chosen ? { background: `${REPO_COLOR}14` } : undefined}>
                  <td className="py-1.5 pr-2 font-semibold">{o.action === 'stay' ? `Stay (${o.name})` : o.name}{!o.feasible && <span className="ml-1 text-[10px] font-normal">not allowed</span>}</td>
                  <td>{o.action === 'stay' ? '–' : fmtNumber(o.km, 1)}</td>
                  <td>{o.action === 'stay' ? '–' : fmtNumber(o.minutes, 0)}</td>
                  <td>{fmtNumber(o.demand, 1)}</td>
                  <td>{fmtQ(o.q)}</td>
                  <td>{o.visits == null ? '–' : fmtNumber(o.visits)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-[11px] leading-snug text-white/40">
            Moves are allowed within the dispatcher&apos;s pickup radius, if the car can arrive before the shift ends, never straight back, and at most 3 between trips.
            An empty km costs what the rules charge for an empty drive to a pickup ({currency} at the city&apos;s value per km).{' '}
            {dqn
              ? 'The Double DQN scores every allowed option with its network and takes the best one (staying wins a tie).'
              : 'The RL table only acts on options seen often enough in training.'}
          </p>
        </div>
      </div>
    </div>
  );
}
