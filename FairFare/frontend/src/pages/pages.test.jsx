import { describe, expect, test, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
import Home from './Home';
import Rider from './Rider';
import Driver from './Driver';
import Control from './Control';
import Compare from './Compare';
import Learn from './Learn';
import Results from './Results';

const pump = (backend, n = 1, dt = 0.2) => act(() => {
  for (let i = 0; i < n; i += 1) backend.server.pump(dt);
});

describe('Home', () => {
  test('wordmark, cities, algorithms, start and the three tabs', async () => {
    renderApp(<Home />);
    expect(screen.getAllByText('FairFare').length).toBeGreaterThan(0);
    expect(screen.getByText('Every hour counts')).toBeInTheDocument();
    const card = await screen.findByTestId('city-bengaluru');
    expect(within(card).getByText('Bengaluru')).toBeInTheDocument();
    expect(within(card).getByText(/synthetic/i)).toBeInTheDocument();
    expect(await screen.findByRole('radio', { name: /FairFare \(hours-aware fairness\)/ })).toBeInTheDocument();
    expect(screen.getByText(/about this data/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /start live demo/i }));
    const rider = await screen.findByTestId('open-rider');
    expect(rider).toHaveAttribute('target', '_blank');
    expect(rider).toHaveAttribute('href', expect.stringContaining('/rider'));
    expect(screen.getByTestId('open-driver')).toHaveAttribute('target', '_blank');
    expect(screen.getByTestId('open-control')).toHaveAttribute('href', expect.stringContaining('/control'));
    expect(screen.getAllByRole('link', { name: /compare/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: /learn/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: /results/i }).length).toBeGreaterThan(0);
  });

  test('the rule chooser: ten rules in four families, one selected, with a card that explains it', async () => {
    renderApp(<Home />);
    const group = await screen.findByRole('radiogroup', { name: 'Dispatch rule' });
    const options = within(group).getAllByRole('radio');
    expect(options).toHaveLength(10);
    for (const fam of ['Used by apps', 'From papers', 'FairFare (the thesis)', 'New extensions']) {
      expect(within(group).getByText(fam)).toBeInTheDocument();
    }
    expect(options.filter((o) => o.getAttribute('aria-checked') === 'true')).toHaveLength(1);
    // the session's rule, the app's default: FairFare + riders
    const ours = within(group).getByRole('radio', { name: /FairFare \+ riders \(no refusals\)/ });
    expect(ours).toHaveAttribute('aria-checked', 'true');
    const card = screen.getByTestId('rule-detail');
    expect(within(card).getByRole('heading', { name: 'FairFare + riders (no refusals)' })).toBeInTheDocument();
    expect(card).toHaveTextContent('Fair means');
    expect(card).toHaveTextContent('equal value per hour (within and between groups) and equal busy share, and no rider refused');
    expect(card).toHaveTextContent('optimal matching per batch, never leaving a rider next to a free driver');
    for (const g of ['Gap 1a', 'Gap 1b', 'Gap 2', 'Gap 3']) expect(card).toHaveTextContent(g);
    expect(within(card).getByRole('link', { name: /how it decides/i })).toHaveAttribute('href', '/learn#algo-ours_riders');
    fireEvent.click(within(group).getByRole('radio', { name: /FairFare \(hours-aware fairness\)/ }));
    expect(within(card).getByRole('heading', { name: 'FairFare (hours-aware fairness)' })).toBeInTheDocument();
    expect(card).toHaveTextContent('greedy, best pair first');
    expect(card).not.toHaveTextContent('Gap 3');
    // the offline week of the chosen city, from the results
    expect(await within(card).findByText('Value per hour, part-time ÷ full-time')).toBeInTheDocument();
    fireEvent.click(within(group).getByRole('radio', { name: /Nearest driver/ }));
    expect(within(group).getByRole('radio', { name: /Nearest driver/ })).toHaveAttribute('aria-checked', 'true');
    expect(ours).toHaveAttribute('aria-checked', 'false');
    expect(within(card).getByRole('heading', { name: 'Nearest driver' })).toBeInTheDocument();
    expect(card).toHaveTextContent('Sends the closest free driver.');
    expect(card).toHaveTextContent('nothing (distance only)');
    expect(card).toHaveTextContent('request by request');
    expect(card).not.toHaveTextContent('Gap 1a');
  });

  test('the chosen rule is the one the session starts with', async () => {
    const backend = makeMock();
    const start = vi.spyOn(backend, 'startSession');
    renderApp(<Home />, { backend });
    const group = await screen.findByRole('radiogroup', { name: 'Dispatch rule' });
    fireEvent.click(within(group).getByRole('radio', { name: /FairFare \+ optimal matching/ }));
    fireEvent.click(screen.getByRole('button', { name: /start live demo/i }));
    await waitFor(() => expect(start).toHaveBeenCalledWith({ city: 'bengaluru', algorithm: 'ours_hungarian' }));
  });

  test("the live session says it started at the city's local time and which day of data it replays", async () => {
    renderApp(<Home />);
    expect(await screen.findByText("Started at Bengaluru's local time (Fri 18:00) · replaying Fri 1 Mar 2024 · speed 10×")).toBeInTheDocument();
    expect(screen.getByText(/each session starts at the city's local time right now/i)).toBeInTheDocument();
  });
});

describe('Rider', () => {
  test('Where to? -> quote -> request -> driver card -> why this driver', async () => {
    const { backend } = renderApp(<Rider />, { route: '/rider' });
    fireEvent.click(await screen.findByRole('button', { name: /where to\?/i }));
    const input = await screen.findByPlaceholderText(/where to\?/i);
    fireEvent.change(input, { target: { value: 'forum' } });
    fireEvent.click(await screen.findByRole('button', { name: /forum mall/i }));
    const request = await screen.findByRole('button', { name: /request fairfare/i });
    expect(screen.getByTestId('quote-fare')).toHaveTextContent(/₹\d/);
    fireEvent.click(request);
    expect(await screen.findByText(/finding your driver/i)).toBeInTheDocument();
    act(() => { backend.server.engine.step(31); });
    pump(backend);
    fireEvent.click(await screen.findByRole('button', { name: /why this driver/i }));
    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.getByText(/would have chosen/i)).toBeInTheDocument();
  });
});

describe('Driver', () => {
  test('persona switcher and the GO button', async () => {
    renderApp(<Driver />, { route: '/driver' });
    expect(await screen.findByRole('tab', { name: /ramesh/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /suresh/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /mohan/i })).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /^(go|go offline)$/i })).toBeInTheDocument();
  });

  test('an offer pops up, Accept starts the pickup', async () => {
    const backend = makeMock({ backgroundDrivers: 0, backgroundDemand: false });
    const s = await backend.session();
    const [ramesh, suresh, mohan] = s.persona_ids;
    await backend.setOnline(suresh, false);
    await backend.setOnline(mohan, false);
    renderApp(<Driver />, { route: `/driver?id=${ramesh}`, backend });
    expect((await screen.findAllByText(/today/i)).length).toBeGreaterThan(0);
    await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
    const geo = await backend.cityGeo(s.city);
    await act(async () => { await backend.requestRide(geo.places[0], geo.places[4]); });
    act(() => { backend.server.engine.step(31); });
    pump(backend, 3, 0.25);
    const accept = await screen.findByRole('button', { name: /accept/i });
    expect(screen.getByText(/you earn/i)).toBeInTheDocument();
    fireEvent.click(accept);
    await waitFor(() => expect((backend.server.engine.persona(ramesh)).status).toBe('to_pickup'));
    pump(backend, 3, 0.25);
    expect(await screen.findByText(/pick up/i)).toBeInTheDocument();
  });
});

describe('Control room', () => {
  test('KPI tiles, controls and stories', async () => {
    const { backend } = renderApp(<Control />, { route: '/control' });
    pump(backend, 2);
    expect(await screen.findByText('Per hour, part-time ÷ full-time')).toBeInTheDocument();
    expect(screen.getByText(/between-group variance/i)).toBeInTheDocument();
    expect(screen.getByText(/service rate/i)).toBeInTheDocument();
    expect(screen.getByText(/average wait/i)).toBeInTheDocument();
    expect(screen.getByText(/total value/i)).toBeInTheDocument();
    expect(screen.getAllByText(/online/i).length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: /ramesh or suresh/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /rush hour/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /mohan waiting/i })).toBeInTheDocument();
    for (const x of ['1x', '5x', '10x', '30x', '60x']) expect(screen.getByRole('radio', { name: x })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /ramesh or suresh/i }));
    const story = await screen.findByTestId('story');
    expect(within(story).getAllByText(/old rule/i).length).toBeGreaterThan(0);
    expect(within(story).getAllByText(/fairfare/i).length).toBeGreaterThan(0);
    expect(within(story).getAllByRole('table')).toHaveLength(2);
  });
});

describe('Compare, Learn, Results', () => {
  test('Compare shows the headline from the data', async () => {
    renderApp(<Compare />, { route: '/compare' });
    expect(await screen.findByRole('heading', { level: 1, name: /compare/i })).toBeInTheDocument();
    const headline = await screen.findByTestId('compare-headline');
    expect(headline).toHaveTextContent(/value per hour, PT ÷ FT \(thesis measure\)/i);
    expect(headline).toHaveTextContent(/\d\.\d\d\s*→\s*\d\.\d\d/);
    expect(screen.getByTestId('compare-pay')).toHaveTextContent(/^Take-home pay: \d\.\d\d → \d\.\d\d$/);
    expect(screen.getByRole('slider')).toBeInTheDocument();
  });

  test('Learn opened from the rider quote (/learn#algo-ours) scrolls to that rule', async () => {
    const spy = vi.spyOn(Element.prototype, 'scrollIntoView');
    renderApp(<Learn />, { route: '/learn#algo-ours' });
    await screen.findByRole('heading', { level: 3, name: 'FairFare (hours-aware fairness)' });
    await waitFor(() => expect(spy).toHaveBeenCalled());
    expect(spy.mock.contexts.at(-1).id).toBe('algo-ours');
    spy.mockRestore();
  });

  test('Learn shows the situation, concepts and every algorithm', async () => {
    renderApp(<Learn />, { route: '/learn' });
    expect(await screen.findByRole('heading', { level: 1, name: /learn/i })).toBeInTheDocument();
    expect(await screen.findByText('Totals versus pay per hour')).toBeInTheDocument();
    expect(screen.getAllByText('FairFare (hours-aware fairness)').length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Ramesh/).length).toBeGreaterThan(0);
  });

  test('Results shows the table and charts', async () => {
    renderApp(<Results />, { route: '/results' });
    expect(await screen.findByRole('heading', { level: 1, name: /results/i })).toBeInTheDocument();
    const table = await screen.findByRole('table');
    expect(within(table).getByText('FairFare (hours-aware fairness)')).toBeInTheDocument();
    expect(within(table).getByText('Nearest driver')).toBeInTheDocument();
  });
});
