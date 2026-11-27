import { describe, expect, test } from 'vitest';
import { render, screen } from '@testing-library/react';
import { linearScale, niceTicks, extent } from './scale';
import { LineChart } from './LineChart';
import { ScatterPlot } from './ScatterPlot';
import { BarChart } from './BarChart';
import { Sparkline } from './Sparkline';
import { fmtRatio } from '../lib/format';

describe('scales', () => {
  test('linear scale maps and inverts', () => {
    const s = linearScale([0, 10], [0, 100]);
    expect(s(5)).toBe(50);
    expect(s.invert(25)).toBe(2.5);
    const flat = linearScale([3, 3], [0, 100]);
    expect(Number.isFinite(flat(3))).toBe(true);
  });
  test('nice ticks', () => {
    expect(niceTicks(0, 1.6, 4)).toEqual([0, 0.5, 1, 1.5]);
    expect(niceTicks(0, 100, 5)).toEqual([0, 20, 40, 60, 80, 100]);
    expect(niceTicks(5, 5, 4)).toEqual([5]);
  });
  test('extent ignores missing values and pads', () => {
    expect(extent([1, null, 3, NaN, 2])).toEqual([1, 3]);
    expect(extent([], { fallback: [0, 1] })).toEqual([0, 1]);
    const [lo, hi] = extent([0, 10], { pad: 0.1 });
    expect(lo).toBeCloseTo(-1);
    expect(hi).toBeCloseTo(11);
  });
});

describe('charts', () => {
  test('line chart draws one path per series and a reference line', () => {
    const { container } = render(
      <LineChart
        width={320}
        height={140}
        series={[
          { id: 'kang', color: '#F97316', points: [[0, 1.1], [1, 1.3], [2, 1.5]] },
          { id: 'ours', color: '#10B981', points: [[0, 1.1], [1, null], [2, 0.98]] },
        ]}
        refY={1}
        yFormat={fmtRatio}
        title="Ratio over time"
      />,
    );
    expect(container.querySelectorAll('path[data-series]')).toHaveLength(2);
    expect(container.querySelector('[data-ref]')).toBeTruthy();
    expect(screen.getByRole('img', { name: 'Ratio over time' })).toBeInTheDocument();
  });

  test('line chart with no data shows an empty state', () => {
    render(<LineChart width={300} height={120} series={[{ id: 'a', color: '#000', points: [] }]} empty="No data yet" />);
    expect(screen.getByText('No data yet')).toBeInTheDocument();
  });

  test('scatter draws a circle per point and labels highlighted ones', () => {
    const { container } = render(
      <ScatterPlot
        width={300}
        height={220}
        points={[
          { id: 1, x: 40, y: 4000, color: '#3B82F6' },
          { id: 2, x: 10, y: 2000, color: '#F97316', highlight: true, label: 'Suresh' },
          { id: 3, x: 8, y: 600, color: '#F97316' },
        ]}
        xLabel="Hours online"
        yLabel="Earnings"
      />,
    );
    expect(container.querySelectorAll('circle[data-point]')).toHaveLength(3);
    expect(screen.getByText('Suresh')).toBeInTheDocument();
    expect(screen.getByText('Hours online')).toBeInTheDocument();
  });

  test('bar chart shows labels, formatted values and the reference line', () => {
    const { container } = render(
      <BarChart
        rows={[
          { id: 'kang', label: 'Old rule', value: 1.54, color: '#64748B' },
          { id: 'ours', label: 'FairFare', value: 0.97, color: '#10B981', highlight: true },
        ]}
        refValue={1}
        refLabel="fair"
        format={fmtRatio}
      />,
    );
    expect(screen.getByText('Old rule')).toBeInTheDocument();
    expect(screen.getByText('1.54')).toBeInTheDocument();
    expect(screen.getByText('0.97')).toBeInTheDocument();
    expect(container.querySelectorAll('[data-bar]')).toHaveLength(2);
    expect(container.querySelector('[data-ref]')).toBeTruthy();
  });

  test('sparkline renders a path', () => {
    const { container } = render(<Sparkline values={[1, 2, 1.5, 1.2]} width={80} height={24} color="#10B981" />);
    expect(container.querySelector('path')).toBeTruthy();
  });
});
