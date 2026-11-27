import { Spinner } from './Skeleton';

/** Shown while the server builds a session (Session.loading). */
export function LoadingOverlay({ session, theme = 'light', className = '' }) {
  if (!session?.loading) return null;
  const dark = theme === 'dark';
  return (
    <div className={`absolute inset-0 z-40 grid place-items-center p-6 backdrop-blur-sm ${dark ? 'bg-ink/70' : 'bg-white/70'} ${className}`}>
      <div className={`flex max-w-xs animate-pop flex-col items-center rounded-3xl px-6 py-6 text-center shadow-2xl ${dark ? 'bg-ink-3 text-white ring-1 ring-white/10' : 'bg-white ring-1 ring-black/5'}`}>
        <Spinner size={26} className="text-accent" />
        <div className="mt-3 text-[16px] font-bold tracking-tight">Warming up {session.city_name || 'the city'}</div>
        <p className={`mt-1 text-[13px] leading-snug ${dark ? 'text-white/60' : 'text-neutral-500'}`}>
          Replaying the week up to now with {session.algorithm_name || 'the chosen rule'}, so every driver starts with the trips, hours and pay they had so far.
        </p>
      </div>
    </div>
  );
}
