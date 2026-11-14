import { describe, expect, test, vi } from 'vitest';
import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
import Driver from './Driver';

const pump = (backend, n = 1, dt = 0.25) => act(() => {
  for (let i = 0; i < n; i += 1) backend.server.pump(dt);
});
const settle = () => act(() => new Promise((r) => setTimeout(r, 5)));

async function personasCity() {
  const backend = makeMock({ backgroundDrivers: 0, backgroundDemand: false });
  const s = await backend.session();
  const geo = await backend.cityGeo(s.city);
  const place = (name) => {
    const p = geo.places.find((x) => x.name === name) ?? geo.nodes.find((x) => x.name === name);
    return { lat: p.lat, lon: p.lon, name: p.name ?? name };
  };
  return { backend, s, ids: s.persona_ids, place };
}

describe('Driver: a paused city', () => {
  test('shows a banner whose Play button starts the city again', async () => {
    const { backend, ids } = await personasCity();
    await backend.control('pause');
    const control = vi.spyOn(backend, 'control');
    renderApp(<Driver />, { route: `/driver?id=${ids[0]}`, backend });
    expect(await screen.findByText('The city is paused')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^play$/i }));
    await waitFor(() => expect(control).toHaveBeenCalledWith('play'));
    await waitFor(() => expect(screen.queryByText('The city is paused')).not.toBeInTheDocument());
  });

  test('a running city has no banner', async () => {
    const { backend, ids } = await personasCity();
    renderApp(<Driver />, { route: `/driver?id=${ids[0]}`, backend });
    await screen.findByRole('tab', { name: /ramesh/i });
    await settle();
    expect(screen.queryByText('The city is paused')).not.toBeInTheDocument();
  });
});

describe('Driver: rides that go to another driver', () => {
  test("a rider's ride that went to someone else shows a toast that opens the decision", async () => {
    const { backend, s, ids, place } = await personasCity();
    const [ramesh] = ids;
    await backend.setOnline(ramesh, false); // Ramesh cannot take it: Suresh or Mohan will
    renderApp(<Driver />, { route: `/driver?id=${ramesh}`, backend });
    await screen.findByRole('tab', { name: /ramesh/i });
    await settle();
    await act(async () => { await backend.requestRide(s.suggested_pickup, place('Forum Mall'), 'Asha'); });
    act(() => { backend.server.engine.step(31); });
    pump(backend, 2);
    const toast = await screen.findByRole('button', { name: /a rider's ride went to (suresh|mohan)/i });
    expect(toast).toHaveTextContent(/why\?/i);
    fireEvent.click(toast);
    expect(await screen.findByRole('dialog', { name: /decision/i })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: /why (suresh|mohan)\?/i })).toBeInTheDocument();
    expect(screen.getByText('Only the three demo drivers competed for this ride')).toBeInTheDocument();
  });

  test('no toast when the offer comes here; the offer card asks for attention', async () => {
    const { backend, s, ids, place } = await personasCity();
    const [ramesh, suresh, mohan] = ids;
    await backend.setOnline(suresh, false);
    await backend.setOnline(mohan, false);
    renderApp(<Driver />, { route: `/driver?id=${ramesh}`, backend });
    await screen.findByRole('tab', { name: /ramesh/i });
    await settle();
    await act(async () => { await backend.requestRide(s.suggested_pickup, place('Forum Mall'), 'Asha'); });
    act(() => { backend.server.engine.step(31); });
    pump(backend, 3);
    await screen.findByRole('button', { name: /accept/i });
    expect(screen.getByTestId('offer-card')).toHaveClass('animate-attention');
    expect(screen.queryByRole('button', { name: /a rider's ride went to/i })).not.toBeInTheDocument();
    // "You earn" is explained: trip value minus the empty drive to the pickup
    const split = screen.getByTestId('earn-split');
    expect(split).toHaveTextContent(/trip/i);
    expect(split).toHaveTextContent(/empty drive/i);
  });

  test('no toast for a background ride offered to another Driver tab', async () => {
    const { backend, ids, place } = await personasCity();
    const [ramesh, suresh, mohan] = ids;
    await backend.setOnline(ramesh, false);
    await backend.setOnline(mohan, false);
    const other = backend.connect('driver', suresh); // Suresh has his own Driver tab open
    renderApp(<Driver />, { route: `/driver?id=${ramesh}`, backend });
    await screen.findByRole('tab', { name: /ramesh/i });
    await settle();
    const suresh0 = await backend.driver(suresh);
    act(() => {
      backend.server.engine.requestRide({ lat: suresh0.lat, lon: suresh0.lon, name: 'Ulsoor' }, place('Forum Mall'), null, { manual: false });
      backend.server.engine.step(31);
    });
    pump(backend, 2);
    await waitFor(() => expect(backend.server.engine.persona(suresh).status).toBe('offered'));
    await settle();
    expect(screen.queryByRole('button', { name: /a rider's ride went to/i })).not.toBeInTheDocument();
    other.close();
  });
});
