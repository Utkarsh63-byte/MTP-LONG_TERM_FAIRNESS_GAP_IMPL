import { describe, expect, test, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../../test/render';
import Control from '../Control';
import { EventFeed, feedTag, riderRideIds } from './Panels';

const ev = (kind, o = {}) => ({
  kind, ride_id: 5, driver_id: null, decision_id: null, manual: false, t: 410430, clock: 'Fri 18:00', text: `${kind} ${o.ride_id ?? 5}`, ...o,
});

describe('rider-tab rides in the event feed', () => {
  const events = [
    ev('assigned', { ride_id: 7, driver_id: 12, decision_id: 3 }),
    ev('offer', { ride_id: 6, driver_id: 201, decision_id: 2, manual: true }),
    ev('requested', { ride_id: 6 }),
    ev('assigned', { ride_id: 5, driver_id: 200, decision_id: 1, manual: true }),
    ev('requested', { ride_id: 5, manual: true }),
  ];

  test('rides are rider-tab rides by their request or by a ride message', () => {
    expect([...riderRideIds(events)]).toEqual([5]);
    expect([...riderRideIds(events, { 9: { id: 9, manual: true } })].sort()).toEqual([5, 9]);
  });

  test('tags: the rider tab, a driver with a tab open, or nothing', () => {
    const ids = riderRideIds(events);
    expect(events.map((e) => feedTag(e, ids))).toEqual([null, 'driver', null, 'rider', 'rider']);
  });

  test('the feed marks rider-tab rides with a badge', () => {
    render(<EventFeed events={events} riderRides={riderRideIds(events)} hideRequests={false} onWhy={() => {}} />);
    expect(screen.getAllByText('Rider tab')).toHaveLength(2);
    expect(screen.getAllByText('Driver tab')).toHaveLength(1);
    const row = screen.getByText('assigned 7').closest('div');
    expect(within(row).queryByText(/tab$/)).not.toBeInTheDocument();
  });
});

describe('Control room spotlight switch', () => {
  test('shows the session spotlight and turns it off and on', async () => {
    const backend = makeMock();
    const control = vi.spyOn(backend, 'control');
    renderApp(<Control />, { route: '/control', backend });
    await act(async () => { backend.server.pump(0.2); });
    const sw = await screen.findByRole('switch', { name: /spotlight/i });
    await waitFor(() => expect(sw).toHaveAttribute('aria-checked', 'true'));
    fireEvent.click(sw);
    await waitFor(() => expect(control).toHaveBeenCalledWith('spotlight', false));
    await waitFor(() => expect(sw).toHaveAttribute('aria-checked', 'false'));
    expect((await backend.session()).spotlight).toBe(false);
    fireEvent.click(sw);
    await waitFor(() => expect(control).toHaveBeenLastCalledWith('spotlight', true));
    await waitFor(() => expect(sw).toHaveAttribute('aria-checked', 'true'));
  });
});
