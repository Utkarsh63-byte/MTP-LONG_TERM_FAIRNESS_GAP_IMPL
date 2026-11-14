import { useState } from 'react';
import { Pause, Play } from 'lucide-react';
import { useBackend, useStoreApi } from '../api/backend';
import { Spinner } from './Skeleton';

/** "The city is paused" with a Play button (Rider and Driver), while session.running is false. */
export function PausedBanner({ session, className = '' }) {
  const backend = useBackend();
  const store = useStoreApi();
  const [busy, setBusy] = useState(false);
  if (!session || session.loading || session.running !== false) return null;
  const play = async () => {
    setBusy(true);
    try {
      const s = await backend.control('play');
      if (s) store.dispatch({ type: 'session', session: s });
    } catch {
      /* the next session message shows the real state */
    } finally {
      setBusy(false);
    }
  };
  return (
    <div role="status" className={`pointer-events-auto flex animate-fade-in items-center gap-3 rounded-2xl bg-neutral-950 py-2 pl-2.5 pr-2 text-white shadow-[0_12px_30px_-10px_rgba(0,0,0,0.55)] ${className}`}>
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-white/10"><Pause size={14} fill="currentColor" /></span>
      <div className="min-w-0 flex-1">
        <div className="text-[14px] font-semibold leading-tight">The city is paused</div>
        <div className="truncate text-[12px] text-white/55">Cars and riders wait until it plays again.</div>
      </div>
      <button type="button" onClick={play} disabled={busy}
        className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full bg-accent px-3.5 text-[13.5px] font-bold text-white transition hover:bg-accent-600 active:scale-95 disabled:opacity-70">
        {busy ? <Spinner size={13} /> : <Play size={13} fill="currentColor" />}
        Play
      </button>
    </div>
  );
}
