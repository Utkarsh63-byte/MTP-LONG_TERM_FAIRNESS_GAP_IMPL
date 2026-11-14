import { describe, expect, test, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../../test/render';
import { fmtRate, fmtRatio } from '../../lib/format';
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

describe('Control room switches', () => {
  test('"Demo focus" shows the session spotlight, explains itself and turns it off and on', async () => {
    const backend = makeMock();
    const control = vi.spyOn(backend, 'control');
    renderApp(<Control />, { route: '/control', backend });
    await act(async () => { backend.server.pump(0.2); });
    const sw = await screen.findByRole('switch', { name: 'Demo focus' });
    expect(sw).toHaveAccessibleDescription('Rides you book in the Rider tab go first to the demo drivers and drivers open in a Driver tab');
    await waitFor(() => expect(sw).toHaveAttribute('aria-checked', 'true'));
    fireEvent.click(sw);
    await waitFor(() => expect(control).toHaveBeenCalledWith('spotlight', false));
    await waitFor(() => expect(sw).toHaveAttribute('aria-checked', 'false'));
    expect((await backend.session()).spotlight).toBe(false);
    fireEvent.click(sw);
    await waitFor(() => expect(control).toHaveBeenLastCalledWith('spotlight', true));
    await waitFor(() => expect(sw).toHaveAttribute('aria-checked', 'true'));
  });

  test('"Never leave a rider waiting" switches the service guarantee', async () => {
    const backend = makeMock();
    const control = vi.spyOn(backend, 'control');
    renderApp(<Control />, { route: '/control', backend });
    await act(async () => { backend.server.pump(0.2); });
    const sw = await screen.findByRole('switch', { name: 'Never leave a rider waiting' });
    expect(sw).toHaveAccessibleDescription(
      "When the rule would let a ride wait, it goes to the rule's best-ranked free driver in reach; with nobody in reach, a Rider-tab ride's pickup radius grows each minute",
    );
    await waitFor(() => expect(sw).toHaveAttribute('aria-checked', 'true'));
    fireEvent.click(sw);
    await waitFor(() => expect(control).toHaveBeenCalledWith('guarantee', false));
    await waitFor(() => expect(sw).toHaveAttribute('aria-checked', 'false'));
    expect((await backend.session()).guarantee).toBe(false);
  });
});

describe('Control room KPI tiles: value and take-home pay', () => {
  async function tiles() {
    const backend = makeMock();
    renderApp(<Control />, { route: '/control', backend });
    await act(async () => { backend.server.pump(0.2); });
    const tile = await screen.findByTestId('kpi-ratio');
    const m = backend.server.engine.metrics();
    return { backend, tile, m };
  }

  test('per hour, part-time ÷ full-time: the value ratio and the take-home pay ratio, both labelled', async () => {
    const { tile, m } = await tiles();
    expect(within(tile).getByText('Per hour, part-time ÷ full-time')).toBeInTheDocument();
    const value = within(tile).getByTestId('kpi-value');
    const pay = within(tile).getByTestId('kpi-pay');
    expect(within(value).getByText('Value')).toBeInTheDocument();
    expect(value).toHaveTextContent(fmtRatio(m.rate_ratio));
    expect(value).toHaveTextContent(`FT ${fmtRate(m.rate_ft, '₹')} · PT ${fmtRate(m.rate_pt, '₹')}`);
    expect(within(pay).getByText('Take-home pay')).toBeInTheDocument();
    expect(pay).toHaveTextContent(fmtRatio(m.pay_ratio));
    expect(pay).toHaveTextContent(`FT ${fmtRate(m.pay_ft, '₹')} · PT ${fmtRate(m.pay_pt, '₹')}`);
    expect(tile).toHaveTextContent('1.00 = equal');
    expect(tile).not.toHaveTextContent(/fair|unfair|uneven/i);
  });

  test('the between-group tile names the thesis measure; totals and charts say value', async () => {
    await tiles();
    expect(screen.getByTestId('kpi-between')).toHaveTextContent('Between-group variance of value per hour (thesis measure)');
    const total = screen.getByTestId('kpi-total');
    expect(total).toHaveTextContent('trip worth minus empty drives');
    expect(within(total).getByText('all trips so far this week')).toBeInTheDocument();
    // every small tile ends with its number and a sub line, so numbers in a row line up
    for (const id of ['kpi-between', 'kpi-total']) {
      expect(within(screen.getByTestId(id)).getByTestId('kpi-figure')).toHaveClass('mt-auto');
    }
    expect(screen.getByText('Value per hour, PT ÷ FT, over the week')).toBeInTheDocument();
    expect(screen.getByText('Hours online vs value')).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/earned by drivers|spotlight|earnings/i);
  });

  test('a story shows the drivers\' value per hour and what each rule balances', async () => {
    const { backend } = await tiles();
    const scenario = vi.spyOn(backend, 'scenario');
    fireEvent.click(screen.getByRole('button', { name: /friday 6 pm/i }));
    const story = await screen.findByTestId('story');
    const d = (await scenario.mock.results[0].value).drivers[0];
    expect(within(story).getAllByText(new RegExp(`value ${fmtRate(d.rate, '₹').replace(/[.$]/g, '\\$&')}`)).length).toBeGreaterThan(0);
    expect(within(story).getByText('Old rule · equal weekly totals of value')).toBeInTheDocument();
    expect(within(story).getByText('FairFare · equal value per hour')).toBeInTheDocument();
    expect(within(story).getByTestId('story-drivers')).not.toHaveTextContent(/pay/i);
    // the demo-mode story text says value too (the server writes its own)
    expect(within(story).getByTestId('story-text')).not.toHaveTextContent(/pay per hour/i);
  });
});
