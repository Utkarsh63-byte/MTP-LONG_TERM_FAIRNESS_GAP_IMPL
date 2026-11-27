import { linearScale, niceTicks, extent } from './scale';
import { useSize } from '../lib/useSize';

const THEMES = {
  light: { grid: '#EEEEEC', label: '#737373', title: '#525252', halo: '#fff' },
  dark: { grid: 'rgba(255,255,255,0.06)', label: '#8B95A1', title: '#A7B0BA', halo: '#0B0F14' },
};

/**
 * points: [{id, x, y, color, r, highlight, label}]. Highlighted points are
 * drawn last, larger, with a label. `smooth` animates moves (live charts).
 */
export function ScatterPlot({
  points, width, height = 220, xDomain, yDomain, xLabel, yLabel, xFormat = String, yFormat = String,
  theme = 'light', title, smooth = false, refLine, empty = 'No drivers yet', className = '',
}) {
  const [ref, size] = useSize({ width, height });
  const t = THEMES[theme] ?? THEMES.light;
  const m = { top: 12, right: 14, bottom: 34, left: 46 };
  const W = Math.max(0, size.width);
  const H = height;
  const xd = xDomain ?? [0, extent(points.map((p) => p.x), { fallback: [0, 1] })[1] * 1.05];
  const yd = yDomain ?? [0, extent(points.map((p) => p.y), { fallback: [0, 1] })[1] * 1.08];
  const x = linearScale(xd, [m.left, Math.max(m.left + 1, W - m.right)]);
  const y = linearScale(yd, [H - m.bottom, m.top]);
  const xt = niceTicks(xd[0], xd[1], 5);
  const yt = niceTicks(yd[0], yd[1], 4);
  const ordered = [...points].sort((a, b) => Number(Boolean(a.highlight)) - Number(Boolean(b.highlight)));

  return (
    <div ref={ref} className={`relative w-full ${className}`} style={{ height: H }}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-label={title || 'scatter plot'} className="block overflow-visible">
          {yt.map((v) => (
            <g key={`y${v}`}>
              <line x1={m.left} x2={W - m.right} y1={y(v)} y2={y(v)} stroke={t.grid} />
              <text x={m.left - 8} y={y(v)} dy="0.32em" textAnchor="end" fontSize="10" fill={t.label} className="tabular">{yFormat(v)}</text>
            </g>
          ))}
          {xt.map((v) => (
            <text key={`x${v}`} x={x(v)} y={H - m.bottom + 14} textAnchor="middle" fontSize="10" fill={t.label} className="tabular">{xFormat(v)}</text>
          ))}
          {refLine && (
            <line
              data-ref
              x1={x(xd[0])} y1={y(refLine.slope * xd[0])}
              x2={x(xd[1])} y2={y(refLine.slope * xd[1])}
              stroke={refLine.color || t.label} strokeOpacity="0.5" strokeDasharray="4 4"
            />
          )}
          {xLabel && <text x={(m.left + W - m.right) / 2} y={H - 4} textAnchor="middle" fontSize="10.5" fontWeight="500" fill={t.title}>{xLabel}</text>}
          {yLabel && (
            <text transform={`translate(11 ${(m.top + H - m.bottom) / 2}) rotate(-90)`} textAnchor="middle" fontSize="10.5" fontWeight="500" fill={t.title}>{yLabel}</text>
          )}
          {ordered.map((p) => {
            const cx = x(Math.min(Math.max(p.x, xd[0]), xd[1]));
            const cy = y(Math.min(Math.max(p.y, yd[0]), yd[1]));
            const r = p.r ?? (p.highlight ? 6 : 3.4);
            return (
              <g
                key={p.id}
                style={{ transform: `translate(${cx}px, ${cy}px)`, transition: smooth ? 'transform 0.8s cubic-bezier(.2,.8,.2,1)' : undefined }}
              >
                <circle
                  data-point
                  r={r}
                  fill={p.color}
                  fillOpacity={p.highlight ? 1 : 0.78}
                  stroke={p.highlight ? t.halo : 'none'}
                  strokeWidth={p.highlight ? 2 : 0}
                />
                {p.highlight && p.label && (
                  <text x={r + 5} y="0" dy="0.32em" fontSize="11" fontWeight="600" fill={theme === 'dark' ? '#F3F4F6' : '#0A0A0A'}
                    paintOrder="stroke" stroke={t.halo} strokeWidth="3" strokeLinejoin="round">{p.label}</text>
                )}
              </g>
            );
          })}
        </svg>
      )}
      {!points.length && (
        <div className={`absolute inset-0 flex items-center justify-center text-xs ${theme === 'dark' ? 'text-white/40' : 'text-neutral-400'}`}>{empty}</div>
      )}
    </div>
  );
}
