import { extent, linearScale } from './scale';

export function Sparkline({ values, width = 80, height = 24, color = '#10B981', refY, strokeWidth = 1.6 }) {
  const ys = values.filter((v) => typeof v === 'number' && Number.isFinite(v));
  if (ys.length < 2) return <svg width={width} height={height} aria-hidden />;
  const [lo, hi] = extent(ys, { include: refY != null ? [refY] : [] });
  const x = linearScale([0, values.length - 1], [1, width - 1]);
  const y = linearScale([lo, hi], [height - 2, 2]);
  let d = '';
  let pen = false;
  values.forEach((v, i) => {
    if (typeof v !== 'number' || !Number.isFinite(v)) { pen = false; return; }
    d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
    pen = true;
  });
  return (
    <svg width={width} height={height} aria-hidden className="block overflow-visible">
      {refY != null && <line x1="0" x2={width} y1={y(refY)} y2={y(refY)} stroke="currentColor" strokeOpacity="0.25" strokeDasharray="2 3" />}
      <path d={d} fill="none" stroke={color} strokeWidth={strokeWidth} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}
