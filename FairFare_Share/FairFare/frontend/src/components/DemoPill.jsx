import { useMode } from '../api/backend';

/** Small "Demo mode" pill shown whenever the in-browser mock is running. */
export function DemoPill({ className = '', dark = false }) {
  const { isMock, reason } = useMode();
  if (!isMock) return null;
  const why = reason === 'requested'
    ? 'Demo mode was asked for in the URL (?mock=1): this tab simulates a small city in your browser.'
    : 'The FairFare server did not answer, so this tab simulates a small city in your browser.';
  return (
    <span
      title={why}
      className={`group inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold tracking-wide backdrop-blur ${dark ? 'bg-amber-400/15 text-amber-200 ring-1 ring-amber-300/25' : 'bg-amber-50/95 text-amber-800 ring-1 ring-amber-200 shadow-sm'} ${className}`}
    >
      <span className="h-1.5 w-1.5 animate-blink rounded-full bg-amber-500" />
      Demo mode
    </span>
  );
}
