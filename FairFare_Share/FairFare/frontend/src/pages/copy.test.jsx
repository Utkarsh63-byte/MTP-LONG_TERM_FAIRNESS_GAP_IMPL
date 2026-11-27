// Copy audit (user test 2): no internal jargon, nothing vague, money says whether it is
// take-home pay or the dispatch value, and numbers come from the API (or the mock).
import { describe, expect, test } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
import { LoadingOverlay } from '../components/LoadingOverlay';
import { DataTable } from '../components/DataTable';
import { DoneSheet, PinSheet } from './rider/RiderSheets';
import { GoButton, IdleSheet } from './driver/DriverPanels';
import { explainChoice } from '../api/mockRules';
import { fmtHours, fmtRate } from '../lib/format';
import Home from './Home';
import Rider from './Rider';
import Driver from './Driver';
import Control from './Control';
import Compare from './Compare';
import Results from './Results';
import Learn from './Learn';

const pump = (backend, n = 1, dt = 0.2) => act(() => { for (let i = 0; i < n; i += 1) backend.server.pump(dt); });
const settle = (ms = 20) => act(() => new Promise((r) => setTimeout(r, ms)));

// words and phrases no screen may show
const BANNED = [
  /spotlight/i, /\bfairly\b/i, /every \d+ seconds/i, /\bslots?\b/i, /\bomega\b/i, /ω/, /momaql/i,
  /popular this evening/i, /earned by drivers/i, /no car nearby/i, /\bround\b/i, /real history/i,
  /PT \/ FT/, /Thanks for rating/i, /undefined|NaN/,
];
function expectClean(where) {
  const text = document.body.textContent;
  for (const re of BANNED) expect(text, `${where}: ${re}`).not.toMatch(re);
}

describe('copy audit: every screen', () => {
  test('home', async () => {
    renderApp(<Home />);
    await screen.findByTestId('city-bengaluru');
    fireEvent.click(screen.getByRole('button', { name: /start live demo/i }));
    await screen.findByTestId('open-rider');
    expectClean('home');
  });

  test('rider: home, search, quote, searching', async () => {
    const backend = makeMock();
    renderApp(<Rider />, { route: '/rider', backend });
    fireEvent.click(await screen.findByRole('button', { name: /where to\?/i }));
    fireEvent.change(await screen.findByPlaceholderText(/where to\?/i), { target: { value: 'forum' } });
    await screen.findByRole('button', { name: /forum rex walk/i });
    expectClean('rider search');
    fireEvent.click(screen.getByRole('button', { name: /forum mall/i }));
    fireEvent.click(await screen.findByRole('button', { name: /request fairfare/i }));
    await screen.findByRole('heading', { name: 'Finding your driver' });
    pump(backend);
    expectClean('rider searching');
  });

  test('driver: online sheet, My week, the driver picker', async () => {
    const backend = makeMock();
    renderApp(<Driver />, { route: '/driver', backend });
    await screen.findByRole('tab', { name: /ramesh/i });
    await settle();
    expectClean('driver');
    fireEvent.click(screen.getByRole('button', { name: 'My week' }));
    await screen.findByRole('dialog', { name: 'My week' });
    expectClean('my week');
    fireEvent.click(screen.getByRole('tab', { name: 'All drivers' }));
    await screen.findAllByTestId('driver-row');
    expectClean('driver picker');
  });

  test('control room with a story and a decision', async () => {
    const backend = makeMock();
    renderApp(<Control />, { route: '/control', backend });
    pump(backend, 2);
    await screen.findByTestId('kpi-ratio');
    for (let i = 0; i < 4; i += 1) { act(() => { backend.server.engine.step(30); }); pump(backend); }
    expectClean('control');
    fireEvent.click(screen.getByRole('button', { name: /ramesh or suresh/i }));
    await screen.findByTestId('story');
    expectClean('story');
  });

  test('compare, results and learn', async () => {
    renderApp(<Compare />, { route: '/compare' });
    await screen.findByTestId('compare-headline');
    expectClean('compare');
  });

  test('results', async () => {
    renderApp(<Results />, { route: '/results' });
    await screen.findAllByRole('table');
    expectClean('results');
  });

  test('learn (mock guide): no hidden jargon, value is called value', async () => {
    renderApp(<Learn />, { route: '/learn' });
    await screen.findByText('Totals versus pay per hour');
    const text = document.body.textContent;
    expect(text).not.toMatch(/spotlight|\bfairly\b|momaql|undefined|NaN/i);
    // every "slot" is explained as a five-minute slot
    expect(text.match(/\bslots?\b/g)?.length ?? 0).toBe(text.match(/five-minute slots?/g)?.length ?? 0);
    expect(screen.getAllByText('Value this week').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Value per hour').length).toBeGreaterThan(0);
    expect(screen.queryByText('Earned this week')).not.toBeInTheDocument();
  });
});

describe('copy audit: the strings this update rewrote', () => {
  test('loading: what the warm start does', () => {
    render(<LoadingOverlay session={{ loading: true, city_name: 'Chicago', algorithm_name: 'FairFare (hours-aware fairness)' }} />);
    expect(screen.getByText('Warming up Chicago')).toBeInTheDocument();
    expect(screen.getByText('Replaying the week up to now with FairFare (hours-aware fairness), so every driver starts with the trips, hours and pay they had so far.')).toBeInTheDocument();
  });

  test('home: the tip names the offer time from the session', async () => {
    const backend = makeMock();
    const s = await backend.session();
    renderApp(<Home />, { backend });
    expect(await screen.findByText(`Tip: put the three tabs side by side. An offer to a driver open in a Driver tab waits ${s.offer_timeout_s} seconds for Accept or Decline.`)).toBeInTheDocument();
    expect(screen.getByText('Drive as Ramesh, Suresh, Mohan or any other driver. Offers wait for your Accept.')).toBeInTheDocument();
    expect(screen.getByText('Every car and every decision, with the per-hour value and pay ratios as they change.')).toBeInTheDocument();
  });

  test('my week: an empty trip list says only what it shows', async () => {
    const { WeekSheet } = await import('./driver/DriverPanels');
    const me = {
      name: 'Maria C.', group: 1, persona: 'Part-time driver, about 12 hours this week.', recent: [],
      week: { hours: 10, earnings: 90, rate: 9, busy_share: 0.4, trips: 8, scheduled_hours: 12 },
      fleet: { rate_avg: 7, rate_ft: 7, rate_pt: 7.2 },
    };
    render(<WeekSheet me={me} currency="$" />);
    expect(screen.getByText('No finished trips to list yet.')).toBeInTheDocument();
  });

  test('rider: rating, map pin sheets', () => {
    const ride = { id: 1, status: 'completed', fare: 140, currency: '₹', distance_km: 4.2, duration_min: 16, dropoff: { name: 'Forum Mall' }, driver: { name: 'Ramesh Kumar' } };
    render(<DoneSheet ride={ride} rating={4} onRate={() => {}} onDone={() => {}} currency="₹" />);
    expect(screen.getByText('You rated this ride 4 stars')).toBeInTheDocument();
    render(<PinSheet field="pickup" cityName="Bengaluru" onBack={() => {}} />);
    expect(screen.getByText("Tap a spot inside FairFare's Bengaluru area to drop the pin.")).toBeInTheDocument();
    render(<PinSheet field="dropoff" cityName="Bengaluru" onBack={() => {}} />);
    expect(screen.getByText("Tap a spot to drop the pin. Drop-offs can also be outside FairFare's Bengaluru area.")).toBeInTheDocument();
  });

  test('driver: pay in the cards is written like the header (cents for $)', () => {
    const me = {
      name: 'Abdul P.', group: 0, status: 'idle', today: { earnings: 20.99, trips: 2, hours: 5.6 },
      week: { hours: 28.3, earnings: 169.38, rate: 5.96, busy_share: 0.4, trips: 13, scheduled_hours: 30 },
      fleet: { rate_avg: 6.78, rate_ft: 6.74, rate_pt: 6.81 },
    };
    render(<IdleSheet me={me} currency="$" />);
    expect(screen.getByText('Pay today').parentElement).toHaveTextContent('$20.99');
    expect(screen.getByText('Pay this week').parentElement).toHaveTextContent('$169.38');
  });

  test('rider: the quote puts the drop-off time on its own line', async () => {
    const { QuoteSheet } = await import('./rider/RiderSheets');
    const quote = {
      fare: 15.15, currency: '$', distance_km: 4.3, duration_min: 20, pickup_eta_min: 5, traffic_factor: 1,
      pickup: { lat: 0, lon: 0 }, dropoff: { lat: 0, lon: 0 }, dropoff_outside_km: 0,
    };
    render(<QuoteSheet pickup={{ name: 'West 62nd Street' }} dropoff={{ name: 'Empire State Building' }} quote={quote}
      onRetry={() => {}} onRequest={() => {}} onEdit={() => {}} currency="$" clock="Tue 19:47"
      algorithm="ours" algorithmName="FairFare (hours-aware fairness)" learnHref="/learn" />);
    expect(screen.getByText('Nearest free driver 5 min away')).toBeInTheDocument();
    expect(screen.getByText('4.3 km · 20 min trip')).toBeInTheDocument();
    expect(screen.getByText('Drop-off about 20:12')).toBeInTheDocument();
  });

  test('driver: idle status and the go-offline button say what they do', () => {
    const me = {
      name: 'Ramesh Kumar', group: 0, status: 'idle', today: { earnings: 900, trips: 6, hours: 9 },
      week: { hours: 50, earnings: 6600, rate: 132, busy_share: 0.6, trips: 60, scheduled_hours: 61 },
      fleet: { rate_avg: 150, rate_ft: 150, rate_pt: 160 },
    };
    render(<IdleSheet me={me} currency="₹" />);
    expect(screen.getByText('Waiting for a trip offer')).toBeInTheDocument();
    render(<GoButton online onClick={() => {}} />);
    expect(screen.getByRole('button', { name: 'Go offline' })).toHaveTextContent('Go offline');
  });

  test('control room: the traffic and demand menus say what they change', async () => {
    renderApp(<Control />, { route: '/control' });
    const traffic = await screen.findByRole('combobox', { name: 'Traffic' });
    expect(traffic.closest('label')).toHaveAttribute('title', 'Trip times, as a multiple of normal traffic');
    const demand = screen.getByRole('combobox', { name: 'Demand' });
    expect(demand.closest('label')).toHaveAttribute('title', 'Riders asking for rides, as a multiple of normal; above 1 it also raises fares by the same factor');
  });

  test('learn tables: thesis numbers are value, with plain names', () => {
    render(<DataTable rows={[{ name: 'Ramesh', hours_week: 40, earned_week: 4000, rate: 100, deadhead_cost: 12, occupancy_slots: 4, pay_within: 1, pay_between: 2 }]} />);
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
      'Driver', 'Hours this week', 'Value this week', 'Value per hour', 'Empty drive cost', 'Busy time (five-minute slots)',
      'Pay penalty, within groups', 'Pay penalty, between groups',
    ]);
  });

  test('mock decisions explain with value per hour, not pay', () => {
    const fmt = { rate: (x) => fmtRate(x, '₹'), hours: (x) => fmtHours(x) };
    const chosen = { name: 'Mohan Rao', rate: 52, hours_week: 12, value: 10, pay_penalty: -5, access_penalty: 0, future: 0 };
    const runner = { name: 'Suresh Gowda', rate: 142, hours_week: 10, value: 12, pay_penalty: 9, access_penalty: 0, future: 0 };
    expect(explainChoice('ours', chosen, runner, fmt)).toBe(
      'FairFare (hours-aware fairness) sent Mohan Rao (value ₹52/h so far over 12.0 h) instead of Suresh Gowda: the main reason is a lower value per hour so far (₹52/h against ₹142/h).',
    );
    expect(explainChoice('kang', { ...chosen, pay_penalty: -9 }, runner, fmt)).toMatch(/a lower weekly total of value\.$/);
  });

  test('mock events: assignments, offers, time-outs and expiries in the server\'s words', async () => {
    const backend = makeMock({ backgroundDrivers: 0, backgroundDemand: false });
    const s = await backend.session();
    const geo = await backend.cityGeo(s.city);
    const [ramesh, suresh, mohan] = s.persona_ids;
    await backend.setOnline(suresh, false);
    await backend.setOnline(mohan, false);
    const { engine } = backend.server;
    await backend.requestRide(s.suggested_pickup, geo.places[4]);
    engine.step(31);
    const assigned = engine.drainEvents().find((e) => e.kind === 'assigned');
    expect(assigned.text).toMatch(/^Ride #\d+ at .+ goes to Ramesh K\., \d+\.\d km away$/);
    const tab = backend.connect('driver', ramesh);
    await settle(5);
    for (let i = 0; i < 400 && engine.persona(ramesh).status !== 'idle'; i += 1) engine.step(10); // the first trip ends
    expect(engine.persona(ramesh).status).toBe('idle');
    engine.drainEvents();
    const here = engine.persona(ramesh); // a ride where Ramesh now is
    await backend.requestRide({ lat: here.lat, lon: here.lon, name: 'Here' }, geo.places[2]);
    engine.step(31);
    expect(engine.drainEvents().find((e) => e.kind === 'offer').text).toMatch(/^Ramesh K\. got an offer for ride #\d+ at /);
    tab.close();
    await backend.setOnline(ramesh, false);
    const r = await backend.requestRide(s.suggested_pickup, geo.places[2]);
    engine.step(901);
    const expired = engine.drainEvents().find((e) => e.kind === 'expired' && e.ride_id === r.id);
    expect(expired.text).toMatch(/^Ride #\d+ at .+ expired after 15 minutes without a driver$/);
  });
});

describe('copy audit: an expired request', () => {
  test('says what happened without a made-up time', async () => {
    const backend = makeMock({ backgroundDrivers: 0, backgroundDemand: false });
    const s = await backend.session();
    for (const id of s.persona_ids) await backend.setOnline(id, false);
    renderApp(<Rider />, { route: '/rider', backend });
    fireEvent.click(await screen.findByRole('button', { name: /where to\?/i }));
    fireEvent.change(await screen.findByPlaceholderText(/where to\?/i), { target: { value: 'forum' } });
    fireEvent.click(await screen.findByRole('button', { name: /forum mall/i }));
    fireEvent.click(await screen.findByRole('button', { name: /request fairfare/i }));
    await screen.findByRole('heading', { name: 'Finding your driver' });
    act(() => { backend.server.engine.step(910); });
    pump(backend);
    const sheet = await screen.findByRole('heading', { name: 'No driver reached you in time' });
    expect(within(sheet.parentElement).getByText('No driver could reach your pickup before the request timed out. Try again in a moment.')).toBeInTheDocument();
    await waitFor(() => expectClean('expired'));
  });
});
