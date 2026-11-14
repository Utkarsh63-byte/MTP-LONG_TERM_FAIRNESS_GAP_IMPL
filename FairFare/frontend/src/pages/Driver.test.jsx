import { describe, expect, test, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
import { fmtKm, fmtMin, fmtMoney, fmtPct, fmtRate } from '../lib/format';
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
    expect(screen.getByText('Only the demo drivers and drivers open in a Driver tab competed for this ride')).toBeInTheDocument();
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
  });
});

describe('Driver: money on the driver screens is pay', () => {
  const noValueWords = () => expect(document.body.textContent).not.toMatch(/earned|earnings|value/i);

  test('the header, the online sheet and My week say "pay" and show the pay numbers', async () => {
    const { backend, ids } = await personasCity();
    const me = await backend.driver(ids[0]); // Ramesh is online on Friday at 18:00
    renderApp(<Driver />, { route: `/driver?id=${ids[0]}`, backend });
    const head = await screen.findByRole('button', { name: /pay today/i });
    // the pay pill sits in the middle column of a three-column row, so it is centred
    expect(head.parentElement).toHaveClass('grid-cols-[1fr_auto_1fr]');
    expect(head).toHaveTextContent(fmtMoney(me.today.earnings, '₹'));
    expect(head).toHaveTextContent(`pay today · ${fmtRate(me.week.rate, '₹')} this week`);
    const today = screen.getByText('Pay today').closest('div');
    expect(today.parentElement).toHaveTextContent(fmtMoney(me.today.earnings, '₹', { decimals: 0 }));
    const week = screen.getByText('Pay this week').closest('div');
    expect(week.parentElement).toHaveTextContent(fmtMoney(me.week.earnings, '₹', { decimals: 0 }));
    expect(screen.getByText('Pay per hour this week')).toBeInTheDocument();
    noValueWords();

    fireEvent.click(screen.getByRole('button', { name: 'My week' }));
    const sheet = await screen.findByRole('dialog', { name: 'My week' });
    const stat = (label) => within(sheet).getByText(label).parentElement;
    expect(stat('Pay this week')).toHaveTextContent(fmtMoney(me.week.earnings, '₹', { decimals: 0 }));
    expect(stat('Pay per hour')).toHaveTextContent(fmtRate(me.week.rate, '₹'));
    expect(within(sheet).getByText('Your pay per hour against the fleet')).toBeInTheDocument();
    expect(within(sheet).getAllByText(fmtRate(me.fleet.rate_ft, '₹')).length).toBeGreaterThan(0);
    noValueWords();
  });

  test('offline: the week so far in pay', async () => {
    const { backend, ids } = await personasCity();
    await backend.setOnline(ids[0], false);
    const me = await backend.driver(ids[0]);
    renderApp(<Driver />, { route: `/driver?id=${ids[0]}`, backend });
    expect(await screen.findByText('You are offline')).toBeInTheDocument();
    expect(screen.getByText('Pay this week').parentElement).toHaveTextContent(fmtMoney(me.week.earnings, '₹', { decimals: 0 }));
    expect(screen.getByText('Pay per hour').parentElement).toHaveTextContent(fmtRate(me.week.rate, '₹'));
    noValueWords();
  });

  test('a finished trip shows its pay in the toast and in Recent trips', async () => {
    const { backend, s, ids, place } = await personasCity();
    const [ramesh, suresh, mohan] = ids;
    await backend.setOnline(suresh, false);
    await backend.setOnline(mohan, false);
    renderApp(<Driver />, { route: `/driver?id=${ramesh}`, backend });
    await screen.findByRole('tab', { name: /ramesh/i });
    await settle();
    let ride;
    await act(async () => { ride = await backend.requestRide(s.suggested_pickup, place('Forum Mall'), 'Asha'); });
    act(() => { backend.server.engine.step(31); });
    pump(backend, 3);
    fireEvent.click(await screen.findByRole('button', { name: /accept/i }));
    await waitFor(() => expect(backend.server.engine.persona(ramesh).status).toBe('to_pickup'));
    const { engine } = backend.server;
    act(() => { for (let i = 0; i < 600 && engine.ride(ride.id).status !== 'completed'; i += 1) engine.step(10); });
    expect(engine.ride(ride.id).status).toBe('completed');
    backend.server.lastPersonaAt = -Infinity; // send the persona on the next pump
    pump(backend, 1);
    const pay = engine.persona(ramesh).recent[0].earn;
    expect(pay).toBeCloseTo(0.8 * engine.ride(ride.id).fare, 2);
    const toast = (await screen.findByText('Trip complete')).closest('.animate-toast');
    expect(toast).toHaveTextContent(`+${fmtMoney(pay, '₹')}`);
    expect(toast).toHaveTextContent(/pay$/);
    fireEvent.click(screen.getByRole('button', { name: 'My week' }));
    const sheet = await screen.findByRole('dialog', { name: 'My week' });
    const trips = within(sheet).getByRole('region', { name: 'Recent trips' });
    expect(within(trips).getByText('pay')).toBeInTheDocument();
    expect(within(trips).getAllByRole('listitem')[0]).toHaveTextContent(fmtMoney(pay, '₹'));
    noValueWords();
  });
});

describe('Driver: the offer card shows pay, not the dispatch score', () => {
  async function offerTo(from, to) {
    const { backend, ids, place } = await personasCity();
    const [ramesh, suresh, mohan] = ids;
    await backend.setOnline(suresh, false);
    await backend.setOnline(mohan, false);
    renderApp(<Driver />, { route: `/driver?id=${ramesh}`, backend });
    await screen.findByRole('tab', { name: /ramesh/i });
    await settle();
    await act(async () => { await backend.requestRide(place(from), place(to), 'Asha'); });
    act(() => { backend.server.engine.step(31); });
    pump(backend, 3);
    await screen.findByRole('button', { name: /accept/i });
    return { backend, ramesh, offer: backend.server.engine.persona(ramesh).offer, card: screen.getByTestId('offer-card') };
  }

  test('"You earn" is the driver share of the fare, the pickup drive is unpaid', async () => {
    const { offer, card } = await offerTo('UB City', 'Forum Mall');
    expect(offer.earn).toBeCloseTo(offer.driver_share * offer.fare, 2);
    expect(within(card).getByText(/^you earn$/i)).toBeInTheDocument();
    expect(within(card).getByTestId('offer-pay')).toHaveTextContent(fmtMoney(offer.earn, '₹'));
    expect(within(card).getByText(`${fmtPct(offer.driver_share)} of the ${fmtMoney(offer.fare, '₹')} fare`)).toBeInTheDocument();
    expect(within(card).getByText(`${fmtKm(offer.pickup_km)} · ${fmtMin(offer.pickup_min)} away · unpaid`)).toBeInTheDocument();
    // the dispatch score belongs to "Why this driver?", not to the card
    expect(card).not.toHaveTextContent(/empty drive|trip value|score/i);
  });

  test('a trip worth less than its empty drive still shows a positive pay, and no negative number', async () => {
    // far from Ramesh and short: the dispatch value is negative, the pay is not
    const { offer, card } = await offerTo('Vidhana Soudha', 'Cubbon Park');
    expect(offer.dispatch_value).toBeLessThan(0);
    expect(offer.earn).toBeGreaterThan(0);
    expect(within(card).getByTestId('offer-pay')).toHaveTextContent(fmtMoney(offer.earn, '₹'));
    expect(card.textContent).not.toMatch(/[-−]\s?₹/);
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
