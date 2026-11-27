/**
 * Horizontal bars. rows: [{id, label, value, color, highlight, sub}].
 * An optional reference value (e.g. 1.00 = fair) is drawn as a line.
 */
export function BarChart({ rows, refValue, refLabel, format = String, max, theme = 'light', labelWidth = '42%', className = '' }) {
  const values = rows.map((r) => r.value).filter((v) => Number.isFinite(v));
  const top = max ?? (Math.max(...values, refValue ?? 0, 0) * 1.08 || 1);
  const pct = (v) => `${Math.max(0, Math.min(100, (v / top) * 100))}%`;
  const dark = theme === 'dark';
  return (
    <div className={`relative ${className}`}>
      <ul className="space-y-1.5">
        {rows.map((r) => (
          <li key={r.id} className="flex items-center gap-3 text-[13px]">
            <span
              className={`shrink-0 truncate ${r.highlight ? 'font-semibold' : ''} ${dark ? 'text-white/80' : 'text-neutral-700'}`}
              style={{ width: labelWidth }}
              title={r.label}
            >
              {r.label}
            </span>
            <span className={`relative h-5 flex-1 rounded-md ${dark ? 'bg-white/5' : 'bg-neutral-100'}`}>
              <span
                data-bar
                className="absolute inset-y-0 left-0 rounded-md transition-[width] duration-700 ease-out"
                style={{ width: Number.isFinite(r.value) ? pct(r.value) : '0%', background: r.color || (dark ? '#E5E7EB' : '#0A0A0A'), opacity: r.highlight ? 1 : 0.85 }}
              />
              {refValue != null && (
                <span
                  data-ref
                  aria-hidden
                  className={`absolute -inset-y-1 w-px ${dark ? 'bg-white/70' : 'bg-neutral-900'}`}
                  style={{ left: pct(refValue) }}
                />
              )}
            </span>
            <span className={`w-16 shrink-0 text-right tabular ${r.highlight ? 'font-semibold' : ''} ${dark ? 'text-white' : 'text-neutral-900'}`}>
              {format(r.value)}
            </span>
          </li>
        ))}
      </ul>
      {refValue != null && refLabel && (
        <div className={`mt-2 text-right text-[11px] ${dark ? 'text-white/50' : 'text-neutral-500'}`}>
          <span className={`mr-1 inline-block h-3 w-px align-middle ${dark ? 'bg-white/70' : 'bg-neutral-900'}`} />
          {refLabel}
        </div>
      )}
    </div>
  );
}
