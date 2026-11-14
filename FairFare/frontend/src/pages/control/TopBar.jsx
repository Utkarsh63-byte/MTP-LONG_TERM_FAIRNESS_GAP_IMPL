import { useId } from 'react';
import { Pause, Play } from 'lucide-react';
import { Wordmark } from '../../components/Wordmark';
import { DemoPill } from '../../components/DemoPill';
import { splitClock, FAMILIES } from '../../lib/format';
import { FAMILY_ORDER } from '../../api/contract';

export const SPEEDS = [1, 5, 10, 30, 60];
const TRAFFIC = [[1, 'Normal'], [1.3, 'Heavy ×1.3'], [1.6, 'Jam ×1.6'], [2, 'Gridlock ×2']];
const SURGE = [[0.75, 'Quiet ×0.75'], [1, 'Normal'], [1.5, 'Busy ×1.5'], [2, 'Surge ×2']];

function DarkSelect({ label, title, value, onChange, children, disabled, className = '' }) {
  return (
    <label title={title} className={`group relative flex h-10 items-center gap-2 rounded-xl bg-white/[0.06] pl-3 pr-8 ring-1 ring-white/[0.08] transition hover:bg-white/[0.09] ${className}`}>
      <span className="text-[10.5px] font-semibold uppercase tracking-wider text-white/45">{label}</span>
      <select
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label}
        className="min-w-0 max-w-[260px] cursor-pointer appearance-none truncate bg-transparent text-[13px] font-semibold text-white outline-none"
      >
        {children}
      </select>
      <svg className="pointer-events-none absolute right-2.5 h-4 w-4 text-white/50" viewBox="0 0 20 20" fill="currentColor" aria-hidden><path d="M5.5 7.5 10 12l4.5-4.5" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinecap="round" /></svg>
    </label>
  );
}

export const DEMO_FOCUS_TIP = 'Rides you book in the Rider tab go first to the demo drivers and drivers open in a Driver tab';
export const GUARANTEE_TIP = "When the rule would let a ride wait, it goes to the rule's best-ranked free driver in reach; "
  + "with nobody in reach, a Rider-tab ride's pickup radius grows each minute";

/** An on/off session setting with its one-line explanation (shown on hover and focus). */
function Switch({ label, tip, on, disabled, onChange }) {
  const tipId = useId();
  return (
    <span className="group relative inline-flex">
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-label={label}
        aria-describedby={tipId}
        disabled={disabled}
        onClick={() => onChange(!on)}
        className="flex h-10 items-center gap-2.5 rounded-xl bg-white/[0.06] px-3 ring-1 ring-white/[0.08] transition hover:bg-white/[0.09] disabled:opacity-60"
      >
        <span className="whitespace-nowrap text-[12.5px] font-semibold text-white/80">{label}</span>
        <span className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${on ? 'bg-accent' : 'bg-white/15'}`}>
          <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-[left] duration-200 ${on ? 'left-[18px]' : 'left-0.5'}`} />
        </span>
      </button>
      <span id={tipId} role="tooltip"
        className="pointer-events-none absolute right-0 top-full z-30 mt-2 hidden whitespace-nowrap rounded-lg bg-ink-4 px-3 py-2 text-[12px] font-medium text-white/85 shadow-[0_12px_30px_-8px_rgba(0,0,0,0.7)] ring-1 ring-white/10 group-hover:block group-focus-within:block">
        {tip}
      </span>
    </span>
  );
}

function withValue(options, v) {
  if (v == null || options.some(([x]) => Math.abs(x - v) < 1e-9)) return options;
  return [...options, [v, `×${v}`]].sort((a, b) => a[0] - b[0]);
}

export function TopBar({ session, algorithms, connection, onControl, busy }) {
  const { day, time } = splitClock(session?.clock);
  const running = session?.running;
  const grouped = {};
  for (const a of algorithms || []) (grouped[a.family] ||= []).push(a);
  const live = connection === 'open';
  return (
    <header className="flex flex-wrap items-center gap-x-5 gap-y-3 border-b border-white/[0.07] bg-ink/95 px-5 py-3 backdrop-blur">
      <div className="flex items-center gap-4">
        <Wordmark size="sm" dark />
        <div className="hidden h-7 w-px bg-white/10 sm:block" />
        <div className="leading-tight">
          <div className="text-[15px] font-bold tracking-tight">{session?.city_name ?? '…'}</div>
          <div className="flex items-center gap-1.5 text-[11.5px] text-white/50">
            <span className={`h-1.5 w-1.5 rounded-full ${live ? 'bg-accent' : 'animate-blink bg-amber-400'}`} />
            {live ? 'Live' : 'Reconnecting…'} · Control room
          </div>
        </div>
        <DemoPill dark />
      </div>

      <div className="flex items-center gap-3">
        <div className="flex items-baseline gap-2 rounded-2xl bg-white/[0.04] px-4 py-1.5 ring-1 ring-white/[0.06]">
          <span className="text-[13px] font-semibold uppercase tracking-wider text-white/50">{day}</span>
          <span className="text-[30px] font-bold leading-none tracking-tight tabular" aria-label="Simulated clock">{time}</span>
        </div>
        <button
          type="button"
          onClick={() => onControl(running ? 'pause' : 'play')}
          aria-label={running ? 'Pause' : 'Play'}
          disabled={!session || busy}
          className={`grid h-11 w-11 place-items-center rounded-full transition active:scale-95 ${running ? 'bg-white text-ink hover:bg-white/90' : 'bg-accent text-white hover:bg-accent-600'}`}
        >
          {running ? <Pause size={18} fill="currentColor" /> : <Play size={18} fill="currentColor" className="ml-0.5" />}
        </button>
        <div role="radiogroup" aria-label="Speed" className="flex rounded-xl bg-white/[0.06] p-1 ring-1 ring-white/[0.08]">
          {SPEEDS.map((s) => {
            const on = Math.abs((session?.speed ?? 0) - s) < 1e-9;
            return (
              <button key={s} type="button" role="radio" aria-checked={on} aria-label={`${s}x`} disabled={!session || busy}
                onClick={() => onControl('speed', s)}
                className={`rounded-lg px-2.5 py-1.5 text-[12.5px] font-semibold tabular transition-colors ${on ? 'bg-white text-ink' : 'text-white/60 hover:text-white'}`}>
                {s}×
              </button>
            );
          })}
        </div>
      </div>

      <div className="ml-auto flex flex-wrap items-center gap-2">
        <DarkSelect label="Rule" value={session?.algorithm ?? ''} disabled={!session || !algorithms} onChange={(v) => onControl('algorithm', v)}>
          {FAMILY_ORDER.filter((f) => grouped[f]).map((f) => (
            <optgroup key={f} label={FAMILIES[f]?.name ?? f}>
              {grouped[f].map((a) => (
                <option key={a.id} value={a.id} disabled={a.available === false || a.trained === false}>{a.name}</option>
              ))}
            </optgroup>
          ))}
        </DarkSelect>
        <DarkSelect label="Traffic" title="Trip times, as a multiple of normal traffic" value={String(session?.traffic ?? 1)} disabled={!session} onChange={(v) => onControl('traffic', Number(v))}>
          {withValue(TRAFFIC, session?.traffic).map(([v, l]) => <option key={v} value={String(v)}>{l}</option>)}
        </DarkSelect>
        <DarkSelect label="Demand" title="Riders asking for rides, as a multiple of normal; above 1 it also raises fares by the same factor"
          value={String(session?.surge ?? 1)} disabled={!session} onChange={(v) => onControl('surge', Number(v))}>
          {withValue(SURGE, session?.surge).map(([v, l]) => <option key={v} value={String(v)}>{l}</option>)}
        </DarkSelect>
        <Switch label="Demo focus" tip={DEMO_FOCUS_TIP} on={Boolean(session?.spotlight)} disabled={!session || busy} onChange={(v) => onControl('spotlight', v)} />
        <Switch label="Never leave a rider waiting" tip={GUARANTEE_TIP} on={Boolean(session?.guarantee)} disabled={!session || busy} onChange={(v) => onControl('guarantee', v)} />
      </div>
    </header>
  );
}
