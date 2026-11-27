import { AlertCircle, RotateCw } from 'lucide-react';

export function ErrorBox({ error, onRetry, title = 'Something went wrong', theme = 'light', className = '' }) {
  const msg = typeof error === 'string' ? error : error?.message || 'Unknown error.';
  const dark = theme === 'dark';
  return (
    <div role="alert" className={`flex items-start gap-3 rounded-2xl px-4 py-3.5 ${dark ? 'bg-rose-500/10 text-rose-100 ring-1 ring-rose-400/20' : 'bg-rose-50 text-rose-900 ring-1 ring-rose-200'} ${className}`}>
      <AlertCircle size={18} className="mt-0.5 shrink-0" />
      <div className="min-w-0 flex-1">
        <div className="text-[13px] font-semibold">{title}</div>
        <div className={`mt-0.5 text-[13px] ${dark ? 'text-rose-100/80' : 'text-rose-800/90'}`}>{msg}</div>
      </div>
      {onRetry && (
        <button type="button" onClick={onRetry}
          className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] font-semibold transition ${dark ? 'bg-white/10 hover:bg-white/15' : 'bg-white shadow-sm ring-1 ring-rose-200 hover:bg-rose-100'}`}>
          <RotateCw size={13} /> Try again
        </button>
      )}
    </div>
  );
}
