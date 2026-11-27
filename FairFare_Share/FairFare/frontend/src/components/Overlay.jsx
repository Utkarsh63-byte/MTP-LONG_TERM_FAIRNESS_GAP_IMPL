import { useEffect } from 'react';

/**
 * A sheet over the current screen: from the bottom (phone apps) or the right
 * (control room). Closes on Escape and on a click outside.
 */
export function Overlay({ open, onClose, side = 'bottom', theme = 'light', children, label, className = '' }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') onClose?.(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;
  const dark = theme === 'dark';
  if (side === 'right') {
    return (
      <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={label}>
        <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 animate-fade-in bg-black/40 backdrop-blur-[2px]" />
        <div className={`relative h-full w-full max-w-[560px] overflow-y-auto p-6 shadow-2xl animate-[slide-in_.45s_var(--ease-soft)_both] ${dark ? 'bg-ink-2 text-white ring-1 ring-white/10' : 'bg-white'} ${className}`}>
          {children}
        </div>
      </div>
    );
  }
  return (
    <div className="absolute inset-0 z-30 flex flex-col justify-end" role="dialog" aria-modal="true" aria-label={label}>
      <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 animate-fade-in bg-black/35" />
      <div className={`relative max-h-[86%] overflow-y-auto rounded-t-[30px] px-5 pb-9 pt-3 shadow-[0_-12px_40px_-12px_rgba(0,0,0,0.35)] animate-slide-up ${dark ? 'bg-ink-2 text-white' : 'bg-white'} ${className}`}>
        <div className={`mx-auto mb-3 h-1.5 w-10 rounded-full ${dark ? 'bg-white/20' : 'bg-neutral-200'}`} />
        {children}
      </div>
    </div>
  );
}
