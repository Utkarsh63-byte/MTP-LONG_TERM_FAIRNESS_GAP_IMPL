/** A ring that empties as an offer runs out; the number is whole seconds left. */
export function CountdownRing({ seconds, total = 15, size = 64, stroke = 5, color = '#10B981', track = 'rgba(0,0,0,0.08)', className = '' }) {
  const s = Math.max(0, Math.min(total, seconds ?? 0));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const frac = total > 0 ? s / total : 0;
  const urgent = s <= 5;
  const col = urgent ? '#EF4444' : color;
  return (
    <div className={`relative grid place-items-center ${className}`} style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={track} strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={col}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - frac)}
          style={{ transition: 'stroke-dashoffset 0.25s linear, stroke 0.3s' }}
        />
      </svg>
      <span className="absolute text-[19px] font-bold tabular" style={{ color: urgent ? '#EF4444' : undefined }} aria-label={`${Math.ceil(s)} seconds left`}>
        {Math.ceil(s)}
      </span>
    </div>
  );
}
