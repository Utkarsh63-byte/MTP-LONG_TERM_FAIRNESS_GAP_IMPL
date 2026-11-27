import { useMemo } from 'react';
import { linearScale, niceTicks, extent } from './scale';
import { useSize } from '../lib/useSize';

const THEMES = {
  light: { grid: '#EEEEEC', axis: '#A3A3A3', ref: '#0A0A0A', label: '#737373', cursor: '#0A0A0A' },
  dark: { grid: 'rgba(255,255,255,0.06)', axis: '#6B7785', ref: '#E5E7EB', label: '#8B95A1', cursor: '#E5E7EB' },
};

function pathOf(points, x, y) {
  let d = '';
  let pen = false;
  for (const [px, py] of points) {
    if (py == null || !Number.isFinite(py) || !Number.isFinite(px)) { pen = false; continue; }
    d += `${pen ? 'L' : 'M'}${x(px).toFixed(1)},${y(py).toFixed(1)}`;
    pen = true;
  }
  return d;
}

/**
 * Multi-series line chart. series: [{id, color, points: [[x, y|null]], dashed, label}]
 */
export function LineChart({
  series, width, height = 160, xDomain, yDomain, refY, refLabel, xTicks = 5, yTicks = 4,
  xFormat = (v) => String(v), yFormat = (v) => String(v), title, empty = 'No data yet',
  theme = 'light', cursorX, area = false, margin, className = '',
}) {
  const [ref, size] = useSize({ width, height });
  const t = THEMES[theme] ?? THEMES.light;
  const m = { top: 10, right: 12, bottom: 22, left: 40, ...margin };
  const W = Math.max(0, size.width);
  const H = height;
  const allY = series.flatMap((s) => s.points.map((p) => p[1]));
  const allX = series.flatMap((s) => s.points.filter((p) => p[1] != null).map((p) => p[0]));
  const hasData = allY.some((v) => typeof v === 'number' && Number.isFinite(v));
  const xd = xDomain ?? extent(allX, { fallback: [0, 1] });
  const yd = yDomain ?? extent(allY, { pad: 0.12, include: refY != null ? [refY] : [], fallback: [0, 1] });
  const x = linearScale(xd, [m.left, Math.max(m.left + 1, W - m.right)]);
  const y = linearScale(yd, [H - m.bottom, m.top]);
  const xt = Array.isArray(xTicks) ? xTicks : niceTicks(xd[0], xd[1], xTicks);
  const yt = Array.isArray(yTicks) ? yTicks : niceTicks(yd[0], yd[1], yTicks);

  const paths = useMemo(
    () => series.map((s) => ({ ...s, d: W > 0 ? pathOf(s.points, x, y) : '' })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [series, W, H, xd[0], xd[1], yd[0], yd[1]],
  );

  return (
    <div ref={ref} className={`relative w-full ${className}`} style={{ height: H }}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-label={title || 'line chart'} className="block overflow-visible">
          {yt.map((v) => (
            <g key={`y${v}`}>
              <line x1={m.left} x2={W - m.right} y1={y(v)} y2={y(v)} stroke={t.grid} />
              <text x={m.left - 8} y={y(v)} dy="0.32em" textAnchor="end" fontSize="10" fill={t.label} className="tabular">{yFormat(v)}</text>
            </g>
          ))}
          {xt.map((v) => (
            <text key={`x${v}`} x={x(v)} y={H - 6} textAnchor="middle" fontSize="10" fill={t.label} className="tabular">{xFormat(v)}</text>
          ))}
          {refY != null && Number.isFinite(refY) && (
            <g data-ref>
              <line x1={m.left} x2={W - m.right} y1={y(refY)} y2={y(refY)} stroke={t.ref} strokeOpacity="0.5" strokeDasharray="4 4" />
              {refLabel && (
                <text x={W - m.right} y={y(refY) - 5} textAnchor="end" fontSize="10" fontWeight="600" fill={t.ref} fillOpacity="0.7">{refLabel}</text>
              )}
            </g>
          )}
          {area && paths[0]?.d && (
            <path
              d={`${paths[0].d}L${x(paths[0].points.filter((p) => p[1] != null).at(-1)?.[0] ?? xd[1])},${H - m.bottom}L${x(paths[0].points.find((p) => p[1] != null)?.[0] ?? xd[0])},${H - m.bottom}Z`}
              fill={paths[0].color}
              fillOpacity="0.08"
            />
          )}
          {paths.map((s) => (
            <path
              key={s.id}
              data-series={s.id}
              d={s.d}
              fill="none"
              stroke={s.color}
              strokeWidth={s.width ?? 2}
              strokeLinejoin="round"
              strokeLinecap="round"
              strokeDasharray={s.dashed ? '5 4' : undefined}
            />
          ))}
          {cursorX != null && Number.isFinite(cursorX) && (
            <g>
              <line x1={x(cursorX)} x2={x(cursorX)} y1={m.top} y2={H - m.bottom} stroke={t.cursor} strokeOpacity="0.35" />
              {paths.map((s) => {
                const p = nearestPoint(s.points, cursorX);
                return p ? <circle key={s.id} cx={x(p[0])} cy={y(p[1])} r="3.5" fill={s.color} stroke={theme === 'dark' ? '#0B0F14' : '#fff'} strokeWidth="1.5" /> : null;
              })}
            </g>
          )}
        </svg>
      )}
      {!hasData && (
        <div className={`absolute inset-0 flex items-center justify-center text-xs ${theme === 'dark' ? 'text-white/40' : 'text-neutral-400'}`}>{empty}</div>
      )}
    </div>
  );
}

function nearestPoint(points, x) {
  let best = null;
  let bd = Infinity;
  for (const p of points) {
    if (p[1] == null || !Number.isFinite(p[1])) continue;
    const d = Math.abs(p[0] - x);
    if (d < bd) { bd = d; best = p; }
  }
  return best;
}
