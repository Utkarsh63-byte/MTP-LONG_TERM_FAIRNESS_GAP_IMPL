import { afterEach, describe, expect, test, vi } from 'vitest';
import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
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

  test('the home sheet lists the demo drivers nearby', async () => {
    const { backend } = renderApp(<Rider />, { route: '/rider' });
    await screen.findByRole('button', { name: /where to\?/i });
    pump(backend);
    expect(await screen.findByText(/^Demo drivers nearby: Ramesh \d+\.\d km · Suresh \d+\.\d km · Mohan \d+\.\d km$/)).toBeInTheDocument();
  });

  test('while searching it says who gets the ride first', async () => {
    const { backend } = renderApp(<Rider />, { route: '/rider' });
    fireEvent.click(await screen.findByRole('button', { name: /where to\?/i }));
    fireEvent.change(await screen.findByPlaceholderText(/where to\?/i), { target: { value: 'forum' } });
    fireEvent.click(await screen.findByRole('button', { name: /forum mall/i }));
    fireEvent.click(await screen.findByRole('button', { name: /request fairfare/i }));
    expect(await screen.findByText(/finding your driver/i)).toBeInTheDocument();
    pump(backend);
    expect(await screen.findByText('Offering your ride to Ramesh, Suresh and Mohan')).toBeInTheDocument();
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

  test('a tap outside the service area is refused', async () => {
    renderApp(<Rider />, { route: '/rider' });
    await screen.findByRole('button', { name: /where to\?/i });
    const map = await riderMap();
    await tap(map, 12.3, 76.65);
    expect(await screen.findByText(/outside fairfare's bengaluru area/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /request fairfare/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /where to\?/i })).toBeInTheDocument();
  });
});
