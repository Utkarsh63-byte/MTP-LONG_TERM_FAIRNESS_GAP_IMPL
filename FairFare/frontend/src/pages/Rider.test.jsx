import { afterEach, describe, expect, test, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
import { fmtKmLong } from '../lib/format';
import Rider from './Rider';

async function riderMap() {
  await waitFor(() => expect((globalThis.__maps || []).length).toBeGreaterThan(0));
  return globalThis.__maps.at(-1);
}
const tap = (map, lat, lon) => act(async () => { map.fire('click', { lngLat: { lat, lng: lon } }); });

afterEach(() => { globalThis.__maps = []; });
const pump = (backend, n = 1, dt = 0.2) => act(() => { for (let i = 0; i < n; i += 1) backend.server.pump(dt); });

describe('Rider: spotlight defaults', () => {
  test('the pickup defaults to the place the demo drivers can reach', async () => {
    const backend = makeMock();
    const s = await backend.session();
    expect(s.suggested_pickup?.name).toBeTruthy();
    renderApp(<Rider />, { route: '/rider', backend });
    const change = await screen.findByRole('button', { name: /change/i });
    expect(change).toHaveTextContent(`Pickup at ${s.suggested_pickup.name}`);
  });

  test('the default pickup does not jump when a later session suggests another place', async () => {
    const backend = makeMock();
    const s = await backend.session();
    renderApp(<Rider />, { route: '/rider', backend });
    const change = await screen.findByRole('button', { name: /change/i });
    expect(change).toHaveTextContent(`Pickup at ${s.suggested_pickup.name}`);
    const other = { lat: 12.9507, lon: 77.5848, name: 'Lalbagh' };
    act(() => { backend.server._broadcast('session', { type: 'session', session: { ...backend.server.session(), suggested_pickup: other } }); });
    await act(() => new Promise((r) => setTimeout(r, 20)));
    expect(screen.getByRole('button', { name: /change/i })).toHaveTextContent(`Pickup at ${s.suggested_pickup.name}`);
  });

  test('a suggestion that arrives late replaces the first-place fallback', async () => {
    const backend = makeMock();
    const real = backend.server.session.bind(backend.server);
    const suggested = real().suggested_pickup;
    backend.server.session = () => ({ ...real(), suggested_pickup: null }); // e.g. still warming up
    renderApp(<Rider />, { route: '/rider', backend });
    const geo = await backend.cityGeo('bengaluru');
    expect(await screen.findByRole('button', { name: /change/i })).toHaveTextContent(`Pickup at ${geo.places[0].name}`);
    backend.server.session = real;
    act(() => { backend.server._broadcastSession(); });
    await waitFor(() => expect(screen.getByRole('button', { name: /change/i })).toHaveTextContent(`Pickup at ${suggested.name}`));
  });

  test('the home sheet lists the demo drivers and their distance from the pickup', async () => {
    const { backend } = renderApp(<Rider />, { route: '/rider' });
    await screen.findByRole('button', { name: /where to\?/i });
    pump(backend);
    expect(await screen.findByText(/^Demo drivers from your pickup \(straight line\): Ramesh \d+\.\d km · Suresh \d+\.\d km · Mohan \d+\.\d km$/)).toBeInTheDocument();
  });

  async function requestToForum(backend) {
    renderApp(<Rider />, { route: '/rider', backend });
    fireEvent.click(await screen.findByRole('button', { name: /where to\?/i }));
    fireEvent.change(await screen.findByPlaceholderText(/where to\?/i), { target: { value: 'forum' } });
    fireEvent.click(await screen.findByRole('button', { name: /forum mall/i }));
    fireEvent.click(await screen.findByRole('button', { name: /request fairfare/i }));
    expect(await screen.findByRole('heading', { name: 'Finding your driver' })).toBeInTheDocument();
    pump(backend);
  }

  test('while searching it names the demo-focus drivers the server says can reach the pickup', async () => {
    const backend = makeMock();
    await requestToForum(backend);
    expect(await screen.findByText('FairFare is choosing between Ramesh K., Suresh G. and Mohan R. (demo focus: the drivers you can watch)'))
      .toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/every \d+ seconds|fairly|spotlight/i);
  });

  test('with demo focus off, every driver nearby competes', async () => {
    const backend = makeMock();
    await backend.control('spotlight', false);
    await requestToForum(backend);
    expect(await screen.findByText('FairFare is choosing the driver nearby who keeps pay per hour fair')).toBeInTheDocument();
  });

  test('another rule is named in the searching line', async () => {
    const backend = makeMock();
    await backend.control('algorithm', 'kang');
    await backend.control('spotlight', false);
    await requestToForum(backend);
    expect(await screen.findByText('Old rule: Kang et al. 2024 (equal weekly totals) is choosing a driver nearby')).toBeInTheDocument();
  });

  test('the quote says which rule chooses the driver, with a link to how it works', async () => {
    const backend = makeMock();
    renderApp(<Rider />, { route: '/rider', backend });
    fireEvent.click(await screen.findByRole('button', { name: /where to\?/i }));
    fireEvent.change(await screen.findByPlaceholderText(/where to\?/i), { target: { value: 'forum' } });
    fireEvent.click(await screen.findByRole('button', { name: /forum mall/i }));
    await screen.findByRole('button', { name: /request fairfare/i });
    expect(screen.getByText('Your driver is chosen by FairFare (hours-aware fairness)')).toBeInTheDocument();
    const info = screen.getByRole('link', { name: /how fairfare \(hours-aware fairness\) chooses/i });
    expect(info).toHaveAttribute('href', '/learn#algo-ours');
    expect(info).toHaveAttribute('target', '_blank');
    expect(screen.queryByText(/no car nearby/i)).not.toBeInTheDocument();
  });

  test('an offer on a Driver tab: the rider sees how long the driver has to answer', async () => {
    const backend = makeMock({ backgroundDrivers: 0, backgroundDemand: false });
    const s = await backend.session();
    const [ramesh, suresh, mohan] = s.persona_ids;
    await backend.setOnline(suresh, false);
    await backend.setOnline(mohan, false);
    const tab = backend.connect('driver', ramesh);
    await requestToForum(backend);
    act(() => { backend.server.engine.step(31); });
    pump(backend);
    expect(await screen.findByRole('heading', { name: 'A driver is looking at your request' })).toBeInTheDocument();
    expect(screen.getByText(`They have ${s.offer_timeout_s} seconds to accept; if they do not, FairFare chooses again.`)).toBeInTheDocument();
    tab.close();
  });

  test('with the spotlight off neither line shows', async () => {
    const backend = makeMock();
    await backend.control('spotlight', false);
    renderApp(<Rider />, { route: '/rider', backend });
    await screen.findByRole('button', { name: /where to\?/i });
    pump(backend, 2);
    await act(() => new Promise((r) => setTimeout(r, 20)));
    expect(screen.queryByText(/demo drivers nearby/i)).not.toBeInTheDocument();
  });
});

describe('Rider: popular destinations from the pickup (GET /api/suggestions)', () => {
  const fake = [
    { name: 'Forum Mall', lat: 12.9346, lon: 77.6113, kind: 'shopping', zone: 'Koramangala', rides_per_hour: 23.4 },
    { name: 'Lalbagh', lat: 12.9507, lon: 77.5848, kind: 'park', zone: 'Basavanagudi', rides_per_hour: 0.4 },
  ];

  test('the home sheet lists them with their rides an hour, for the current pickup', async () => {
    const backend = makeMock();
    const s = await backend.session();
    const sugg = vi.spyOn(backend, 'suggestions').mockResolvedValue(fake);
    renderApp(<Rider />, { route: '/rider', backend });
    const block = await screen.findByRole('region', { name: 'Popular from here at this hour' });
    expect(sugg).toHaveBeenCalledWith(s.suggested_pickup.lat, s.suggested_pickup.lon, 3);
    const items = within(block).getAllByRole('button');
    expect(items.map((b) => b.textContent)).toEqual(['Forum Mallabout 23 rides an hour', 'Lalbaghless than 1 ride an hour']);
    expect(screen.queryByText(/popular this evening/i)).not.toBeInTheDocument();
    fireEvent.click(items[0]);
    expect(await screen.findByRole('button', { name: /request fairfare/i })).toBeInTheDocument();
    expect(screen.getAllByText('Forum Mall').length).toBeGreaterThan(0);
  });

  test('the mock computes them from its demand model', async () => {
    const { backend } = renderApp(<Rider />, { route: '/rider' });
    const block = await screen.findByRole('region', { name: 'Popular from here at this hour' });
    const s = await backend.session();
    const real = await backend.suggestions(s.suggested_pickup.lat, s.suggested_pickup.lon, 3);
    expect(real.length).toBeGreaterThan(0);
    expect(within(block).getAllByRole('button')).toHaveLength(real.length);
    expect(within(block).getAllByRole('button')[0]).toHaveTextContent(real[0].name);
  });

  test('no block when there are none', async () => {
    const empty = makeMock();
    empty.suggestions = vi.fn().mockResolvedValue([]);
    renderApp(<Rider />, { route: '/rider', backend: empty });
    await screen.findByRole('button', { name: /where to\?/i });
    await waitFor(() => expect(empty.suggestions).toHaveBeenCalled());
    await act(() => new Promise((r) => setTimeout(r, 10)));
    expect(screen.queryByRole('region', { name: /popular/i })).not.toBeInTheDocument();
  });

  test('no block when the call fails', async () => {
    const broken = makeMock();
    broken.suggestions = vi.fn().mockRejectedValue(new Error('Not found.'));
    renderApp(<Rider />, { route: '/rider', backend: broken });
    await screen.findByRole('button', { name: /where to\?/i });
    await waitFor(() => expect(broken.suggestions).toHaveBeenCalled());
    await act(() => new Promise((r) => setTimeout(r, 10)));
    expect(screen.queryByRole('region', { name: /popular/i })).not.toBeInTheDocument();
    expect(screen.queryByText('Not found.')).not.toBeInTheDocument();
  });
});

describe('Rider: a paused city', () => {
  test('shows a banner whose Play button starts the city again', async () => {
    const backend = makeMock();
    await backend.control('pause');
    const control = vi.spyOn(backend, 'control');
    renderApp(<Rider />, { route: '/rider', backend });
    expect(await screen.findByText('The city is paused')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^play$/i }));
    await waitFor(() => expect(control).toHaveBeenCalledWith('play'));
    await waitFor(() => expect(screen.queryByText('The city is paused')).not.toBeInTheDocument());
    expect((await backend.session()).running).toBe(true);
  });

  test('a running city has no banner', async () => {
    renderApp(<Rider />, { route: '/rider' });
    await screen.findByRole('button', { name: /where to\?/i });
    expect(screen.queryByText('The city is paused')).not.toBeInTheDocument();
  });
});

describe('Rider: pick a place on the map', () => {
  test('a tap on the map sets the drop-off, names it and quotes', async () => {
    const backend = makeMock();
    const reverse = vi.spyOn(backend, 'reverse');
    renderApp(<Rider />, { route: '/rider', backend });
    await screen.findByRole('button', { name: /where to\?/i });
    const map = await riderMap();
    await tap(map, 12.9348, 77.6115); // next to Forum Mall
    expect(await screen.findByRole('button', { name: /request fairfare/i })).toBeInTheDocument();
    expect(reverse).toHaveBeenCalledWith(12.9348, 77.6115, 'bengaluru');
    expect(screen.getAllByText('Forum Mall').length).toBeGreaterThan(0);
    expect(await screen.findByTestId('quote-fare')).toHaveTextContent(/₹\d/);
  });

  test('a tap in the quote changes the drop-off', async () => {
    renderApp(<Rider />, { route: '/rider' });
    await screen.findByRole('button', { name: /where to\?/i });
    const map = await riderMap();
    await tap(map, 12.9348, 77.6115);
    await screen.findByRole('button', { name: /request fairfare/i });
    await tap(map, 12.9509, 77.5849); // Lalbagh
    await waitFor(() => expect(screen.getAllByText('Lalbagh').length).toBeGreaterThan(0));
    expect(screen.queryByText('Forum Mall')).not.toBeInTheDocument();
  });

  test('while editing the pickup, "Choose on the map" and a tap set the pickup', async () => {
    renderApp(<Rider />, { route: '/rider' });
    fireEvent.click(await screen.findByRole('button', { name: /change/i }));
    fireEvent.click(await screen.findByRole('button', { name: /choose on the map/i }));
    expect(await screen.findByText(/set your pickup on the map/i)).toBeInTheDocument();
    const map = await riderMap();
    await tap(map, 12.9765, 77.5931); // Cubbon Park
    // no drop-off yet: back to the search, now for the destination
    await screen.findByPlaceholderText(/where to\?/i);
    expect(screen.getByPlaceholderText(/pickup location/i)).toHaveValue('Cubbon Park');
  });

  test('a drop-off pinned on the pickup gets the server\'s "same place" answer', async () => {
    const backend = makeMock();
    const s = await backend.session();
    renderApp(<Rider />, { route: '/rider', backend });
    await screen.findByRole('button', { name: /where to\?/i });
    const map = await riderMap();
    await tap(map, s.suggested_pickup.lat + 0.0001, s.suggested_pickup.lon);
    expect(await screen.findByText('Could not price this trip')).toBeInTheDocument();
    expect(screen.getByText(/same place/i)).toBeInTheDocument();
  });

  test('a drop-off tapped too far outside the service area is refused', async () => {
    renderApp(<Rider />, { route: '/rider' });
    await screen.findByRole('button', { name: /where to\?/i });
    const map = await riderMap();
    await tap(map, 12.3, 76.65); // Mysuru, far beyond any drop-off
    expect(await screen.findByText(/^Too far: that spot is \d+ km outside FairFare's Bengaluru area$/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /request fairfare/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /where to\?/i })).toBeInTheDocument();
  });

  test('a drop-off tapped a few km outside the area is priced, and the quote says how far out', async () => {
    const backend = makeMock();
    const reverse = vi.spyOn(backend, 'reverse');
    renderApp(<Rider />, { route: '/rider', backend });
    await screen.findByRole('button', { name: /where to\?/i });
    const map = await riderMap();
    await tap(map, 13.1, 77.596); // north of Hebbal, outside the zones
    const r = await reverse.mock.results[0].value;
    expect(r.can_dropoff).toBe(true);
    expect(r.outside_km).toBeGreaterThan(1.5);
    expect(await screen.findByRole('button', { name: /request fairfare/i })).toBeInTheDocument();
    expect(await screen.findByText(`Drop-off ${fmtKmLong(r.outside_km)} outside FairFare's Bengaluru area: the fare covers the drive there`))
      .toBeInTheDocument();
  });

  test('a pickup tapped outside the service area is refused', async () => {
    renderApp(<Rider />, { route: '/rider' });
    fireEvent.click(await screen.findByRole('button', { name: /change/i }));
    fireEvent.click(await screen.findByRole('button', { name: /choose on the map/i }));
    const map = await riderMap();
    await tap(map, 13.1, 77.596); // a drop-off could go here, a pickup cannot
    expect(await screen.findByText(/^Pickups only inside FairFare's Bengaluru area: that spot is \d+(\.\d)? km outside it$/)).toBeInTheDocument();
    expect(screen.getByText(/set your pickup on the map/i)).toBeInTheDocument();
  });
});
