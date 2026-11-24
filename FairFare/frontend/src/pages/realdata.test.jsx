// Compare and Results against payloads saved from the real server
// (src/test/fixtures: /api/compare/bengaluru?a=kang&b=ours with 8 drivers per
// scatter snapshot, /api/results/nyc and /api/results/bengaluru, /api/cities).
import { describe, expect, test, vi } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
import Compare, { change, frameAtHour } from './Compare';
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
    expect(resultsNyc.rows).toHaveLength(10);
    expect(resultsNyc.rows.map((r) => r.algorithm)).toContain('ours_riders');
    expect(resultsNyc.research_reference).not.toBeNull();
    expect(resultsBlr.research_reference).toBeNull();
    // user test 2: take-home pay next to the value the rules balance
    expect(compareFixture.summary.a.pay_ratio).toEqual(expect.any(Number));
    expect(compareFixture.frames.at(-1).b.pay_ratio).toEqual(expect.any(Number));
    expect(resultsNyc.rows.every((r) => Number.isFinite(r.pay_ratio) && Number.isFinite(r.pay_total))).toBe(true);
  });

  test('a relative change is never rounded up to 100% unless it is 100%', () => {
    const down = { better: 'down', rel: true };
    expect(change(down, 3.4, 0.00916).text).toBe('−99.7%'); // NYC between-group variance, kang -> ours
    expect(change(down, 123.34, 0.6217).text).toBe('−99%');
    expect(change(down, 1, 0).text).toBe('−100%');
    expect(change({ better: 'up', rel: true }, 40.4, 39.4).text).toBe('−2.5%');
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

  test('the value ratio is named as the thesis measure, and the take-home pay ratio sits next to it', async () => {
    renderApp(<Compare />, { route: '/compare?city=bengaluru', backend: realBackend() });
    const headline = await screen.findByTestId('compare-headline');
    expect(headline).toHaveTextContent(/^Value per hour, PT ÷ FT \(thesis measure\):/);
    expect(screen.getByTestId('compare-pay')).toHaveTextContent(`Take-home pay: ${a.pay_ratio.toFixed(2)} → ${b.pay_ratio.toFixed(2)}`);
    expect(screen.getByTestId('now-pay-a')).toHaveTextContent(`take-home pay ${last.a.pay_ratio.toFixed(2)}`);
    const pay = screen.getByText('Take-home pay per hour, PT ÷ FT').closest('tr');
    expect(within(pay).getAllByRole('cell').map((c) => c.textContent).slice(1, 3)).toEqual([a.pay_ratio.toFixed(2), b.pay_ratio.toFixed(2)]);
    const value = screen.getByText('Value per hour, PT ÷ FT (thesis measure)').closest('tr');
    expect(within(value).getAllByRole('cell').map((c) => c.textContent).slice(1, 3)).toEqual([a.rate_ratio.toFixed(2), b.rate_ratio.toFixed(2)]);
    expect(document.body.textContent).not.toMatch(/PT \/ FT pay per hour|earnings/i);
    noJunk();
  });

  test('payloads from before the pay fields still render, with dashes', async () => {
    const old = JSON.parse(JSON.stringify(compareFixture));
    for (const s of ['a', 'b']) {
      for (const k of ['pay_ratio', 'pay_ft', 'pay_pt', 'pay_total']) delete old.summary[s][k];
      for (const f of old.frames) delete f[s].pay_ratio;
    }
    const backend = realBackend();
    backend.compare = vi.fn(async () => old);
    renderApp(<Compare />, { route: '/compare?city=bengaluru', backend });
    expect(await screen.findByTestId('compare-pay')).toHaveTextContent('Take-home pay: – → –');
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
  test('all 10 rules, the notes and the thesis reference (nyc)', async () => {
    renderApp(<Results />, { route: '/results?city=nyc', backend: realBackend() });
    const table = (await screen.findAllByRole('table'))[0];
    for (const r of resultsNyc.rows) expect(within(table).getByText(r.name)).toBeInTheDocument();
    expect(within(table).getAllByRole('row')).toHaveLength(11);         // header + 10 rules
    expect(screen.getByText(resultsNyc.notes[0])).toBeInTheDocument();
    expect(screen.getByText(/research reference/i)).toBeInTheDocument();
    noJunk();
  });

  test('the value ratio (thesis measure) and the take-home pay ratio, side by side', async () => {
    renderApp(<Results />, { route: '/results?city=nyc', backend: realBackend() });
    const table = (await screen.findAllByRole('table'))[0];
    const heads = within(table).getAllByRole('columnheader').map((h) => h.textContent);
    const at = heads.indexOf('Value/h PT ÷ FT');
    expect(at).toBeGreaterThan(0);
    expect(heads[at + 1]).toBe('Pay/h PT ÷ FT');
    for (const algo of ['kang', 'ours', 'ours_riders']) {
      const r = resultsNyc.rows.find((x) => x.algorithm === algo);
      const cells = within(within(table).getByText(r.name).closest('tr')).getAllByRole('cell').map((c) => c.textContent);
      expect(cells[at]).toBe(r.rate_ratio.toFixed(2));
      expect(cells[at + 1]).toBe(r.pay_ratio.toFixed(2));
    }
    expect(screen.getByRole('heading', { name: 'Value per hour, PT ÷ FT (thesis measure)' })).toBeInTheDocument();
    expect(screen.getByText(/Value\/h = value per hour, the thesis measure the rules balance/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/what all drivers earned|PT \/ FT pay per hour/i);
    noJunk();
  });

  test('the thesis reference uses the same number formats as the main table', async () => {
    renderApp(<Results />, { route: '/results?city=nyc', backend: realBackend() });
    const [, ref] = await screen.findAllByRole('table');
    expect(within(ref).getByRole('columnheader', { name: 'Value/h PT ÷ FT' })).toBeInTheDocument();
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
