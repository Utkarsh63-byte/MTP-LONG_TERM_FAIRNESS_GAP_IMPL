// Compare and Results against payloads saved from the real server
// (src/test/fixtures: /api/compare/bengaluru?a=kang&b=ours with 8 drivers per
// scatter snapshot, /api/results/nyc and /api/results/bengaluru, /api/cities).
import { describe, expect, test, vi } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
import Compare, { frameAtHour } from './Compare';
import Results from './Results';
import compareFixture from '../test/fixtures/compare_bengaluru_kang_ours.json';
import resultsNyc from '../test/fixtures/results_nyc.json';
import resultsBlr from '../test/fixtures/results_bengaluru.json';
import cities from '../test/fixtures/cities.json';

function realBackend() {
  const backend = makeMock();
  backend.cities = vi.fn(async () => cities);
  backend.compare = vi.fn(async (city) => ({ ...compareFixture, city }));
  backend.results = vi.fn(async (city) => (city === 'nyc' ? resultsNyc : { ...resultsBlr, city }));
  return backend;
}
const noJunk = () => expect(document.body.textContent).not.toMatch(/NaN|undefined|Infinity|null/);

describe('the real shapes', () => {
  test('fixtures look like the server today', () => {
    expect(cities.map((c) => c.id)).toEqual(['nyc', 'chicago', 'bengaluru']);
    expect(compareFixture.frames).toHaveLength(168);
    expect(compareFixture.frames[0].h).toBe(1);
    expect(compareFixture.frames[0].a.rate_ratio).toBeNull();
    expect(compareFixture.scatter.a).toHaveLength(28);
    expect(Number.isInteger(compareFixture.summary.a.idle)).toBe(true);
    expect(resultsNyc.rows).toHaveLength(12);
    expect(resultsNyc.research_reference).not.toBeNull();
    expect(resultsBlr.research_reference).toBeNull();
  });

  test('frameAtHour finds the frame of an hour (real frames start at hour 1)', () => {
    const { frames } = compareFixture;
    expect(frameAtHour(frames, 0)).toBeNull();
    expect(frameAtHour(frames, 0.5)).toBeNull();
    expect(frameAtHour(frames, 1).h).toBe(1);
    expect(frameAtHour(frames, 24.5).h).toBe(24);
    expect(frameAtHour(frames, 168).h).toBe(168);
    expect(frameAtHour(frames, 500).h).toBe(168);
    expect(frameAtHour([{ h: 0 }, { h: 1 }], 0).h).toBe(0);
    expect(frameAtHour([], 3)).toBeNull();
  });
});

describe('Compare with real offline results', () => {
  const { a, b } = compareFixture.summary;
  const last = compareFixture.frames.at(-1);

  test('the headline and the week totals come from the data', async () => {
    renderApp(<Compare />, { route: '/compare?city=bengaluru', backend: realBackend() });
    const headline = await screen.findByTestId('compare-headline');
    expect(headline).toHaveTextContent(new RegExp(`${a.rate_ratio.toFixed(2)}\\s*→\\s*${b.rate_ratio.toFixed(2)}`));
    expect(screen.getByTestId('now-a')).toHaveTextContent(last.a.rate_ratio.toFixed(2));
    expect(screen.getByTestId('now-b')).toHaveTextContent(last.b.rate_ratio.toFixed(2));
    const idle = screen.getByText('Drivers with no trips').closest('tr');
    const cells = within(idle).getAllByRole('cell').map((c) => c.textContent);
    expect(cells).toEqual(['Drivers with no trips', String(a.idle), String(b.idle), `−${a.idle - b.idle}`]);
    noJunk();
  });

  test('early hours have no ratio yet and say so', async () => {
    renderApp(<Compare />, { route: '/compare?city=bengaluru', backend: realBackend() });
    await screen.findByTestId('compare-headline');
    fireEvent.change(screen.getByRole('slider'), { target: { value: '2' } });
    expect(screen.getByTestId('now-a')).toHaveTextContent('–');
    expect(screen.getByText('hour 2 of 168')).toBeInTheDocument();
    noJunk();
  });

  test('the city picker switches city', async () => {
    const backend = realBackend();
    renderApp(<Compare />, { route: '/compare?city=bengaluru', backend });
    await screen.findByTestId('compare-headline');
    for (const name of ['New York City', 'Chicago', 'Bengaluru']) {
      expect(screen.getByRole('button', { name })).toBeInTheDocument();
    }
    fireEvent.click(screen.getByRole('button', { name: 'Chicago' }));
    await waitFor(() => expect(backend.compare).toHaveBeenLastCalledWith('chicago', 'kang', 'ours'));
  });
});

describe('Results with real offline results', () => {
  test('all 12 rules, the notes and the thesis reference (nyc)', async () => {
    renderApp(<Results />, { route: '/results?city=nyc', backend: realBackend() });
    const table = (await screen.findAllByRole('table'))[0];
    for (const r of resultsNyc.rows) expect(within(table).getByText(r.name)).toBeInTheDocument();
    expect(within(table).getAllByRole('row')).toHaveLength(13);
    expect(screen.getByText(resultsNyc.notes[0])).toBeInTheDocument();
    expect(screen.getByText(/research reference/i)).toBeInTheDocument();
    noJunk();
  });

  test('the thesis reference uses the same number formats as the main table', async () => {
    renderApp(<Results />, { route: '/results?city=nyc', backend: realBackend() });
    const [, ref] = await screen.findAllByRole('table');
    expect(within(ref).getByRole('columnheader', { name: 'PT / FT' })).toBeInTheDocument();
    const ours = resultsNyc.research_reference.rows.find((r) => r.method === 'Ours (Gap 1+2)');
    const cells = within(within(ref).getByText('Ours (Gap 1+2)').closest('tr')).getAllByRole('cell').map((c) => c.textContent);
    expect(cells).toEqual([
      'Ours (Gap 1+2)', Math.round(ours.total_utility).toLocaleString('en-US'), ours.rate_group_ratio.toFixed(2),
      String(Number(ours.rate_var_between.toPrecision(3))), String(Number(ours.rate_var.toPrecision(3))),
      String(Number(ours.util_var.toPrecision(3))),
    ]);
    expect(cells[2]).toBe('0.97');
  });

  test('no reference card when the city has none; the picker switches city', async () => {
    const backend = realBackend();
    renderApp(<Results />, { route: '/results?city=bengaluru', backend });
    await screen.findAllByRole('table');
    expect(screen.queryByText(/research reference/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Chicago' }));
    await waitFor(() => expect(backend.results).toHaveBeenLastCalledWith('chicago'));
    noJunk();
  });
});
