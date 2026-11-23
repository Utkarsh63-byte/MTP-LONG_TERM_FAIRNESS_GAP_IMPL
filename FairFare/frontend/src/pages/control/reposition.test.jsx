import { describe, expect, test, vi } from 'vitest';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { makeMock, renderApp } from '../../test/render';
import Control from '../Control';
import { RepositionPanel, repositionEvents } from './Reposition';
import { repositionFeatures } from '../../map/CityMap';
import { RepositionSheet } from '../driver/DriverPanels';
import { PERSONA_STATUSES, REPOSITION_EVENTS, TICK_DRIVER_STATUS } from '../../api/contract';

const MODES = [
  { id: 'off', name: 'Off', available: true },
  { id: 'rl', name: 'RL (learned)', available: true },
  { id: 'demand', name: 'Highest demand', available: true },
  { id: 'random', name: 'Random', available: true },
];
const session = (mode = 'rl', modes = MODES) => ({
  city: 'nyc', clock: 'Fri 18:00', t: 1000,
  reposition: { mode, modes, trained: true, model: { episodes: 40, states_visited: 26485, states_total: 84564 } },
});
const stats = {
  mode: 'rl', moving: 7, started: 31, arrived: 19, interrupted: 4, cancelled: 1, decisions: 400, stays: 369,
  km: 41.5, minutes: 192, cost: 164.1, idle_share: 0.42, idle_min_per_hour: 25.2,
  coverage_requests: 0.97, coverage_demand: 0.93, avg_pickup_km: 1.84,
};
const ev = (kind, o = {}) => ({ kind, ride_id: null, driver_id: 12, decision_id: 9, manual: false, t: 10, clock: 'Fri 18:01', text: `${kind} text`, ...o });

describe('repositioning on the map', () => {
  test('a dashed path per moving car and each destination zone once', () => {
    const geom = { type: 'Polygon', coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]]] };
    const zones = new Map([[4, geom], [7, geom]]);
    const rows = [[12, 4, [[-73.99, 40.75], [-73.98, 40.75], [-73.98, 40.76]], 2000],
      [13, 4, [[-73.97, 40.74], [-73.96, 40.74]], 2100], [14, 9, [[1, 1]], 2200]];
    const { paths, zones: z } = repositionFeatures(rows, zones);
    expect(paths.map((f) => f.properties.id)).toEqual([12, 13]);
    expect(paths[0].geometry.coordinates).toHaveLength(3);
    expect(z.map((f) => f.properties.zone)).toEqual([4]);
    expect(repositionFeatures(null, zones)).toEqual({ paths: [], zones: [] });
  });

  test('the contract knows the new status and events', () => {
    expect(TICK_DRIVER_STATUS[5]).toBe('repositioning');
    expect(PERSONA_STATUSES).toContain('repositioning');
    expect(REPOSITION_EVENTS).toEqual(['reposition', 'reposition_arrived', 'reposition_stopped']);
  });
});

describe('the repositioning panel', () => {
  test('mode selector, stats and the latest moves with their reasons', () => {
    const onControl = vi.fn();
    const onWhy = vi.fn();
    const events = [ev('reposition'), ev('assigned', { ride_id: 3, decision_id: 2 }), ev('reposition_arrived', { decision_id: 8 })];
    render(<RepositionPanel session={session()} metrics={{ reposition: stats }} events={events} onControl={onControl}
      onWhy={onWhy} currency="$" busy={false} isMock={false} />);
    const group = screen.getByRole('radiogroup', { name: 'Repositioning mode' });
    const radios = within(group).getAllByRole('radio');
    expect(radios.map((r) => r.textContent)).toEqual(['Off', 'RL', 'Highest demand', 'Random']);
    expect(within(group).getByRole('radio', { name: 'RL' })).toHaveAttribute('aria-checked', 'true');
    fireEvent.click(within(group).getByRole('radio', { name: 'Highest demand' }));
    expect(onControl).toHaveBeenCalledWith('reposition', 'demand');
    expect(screen.getByTestId('repo-moving')).toHaveTextContent('7');
    expect(screen.getByTestId('repo-moving')).toHaveTextContent('31 moves started');
    expect(screen.getByTestId('repo-outcomes')).toHaveTextContent('4 cut short by a ride');
    expect(screen.getByTestId('repo-distance')).toHaveTextContent('41.5 km');
    expect(screen.getByTestId('repo-idle')).toHaveTextContent('25.2 min');
    expect(screen.getByTestId('repo-coverage')).toHaveTextContent('93%');
    expect(screen.getByTestId('repo-pickup')).toHaveTextContent('1.84 km');
    expect(screen.getByText('table: 40 episodes · 26,485 states')).toBeInTheDocument();
    // only repositioning events, each with a why button
    expect(screen.getByText('reposition text')).toBeInTheDocument();
    expect(screen.queryByText('assigned text')).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole('button', { name: /why/ })[0]);
    expect(onWhy).toHaveBeenCalledWith(9);
    expect(repositionEvents(events)).toHaveLength(2);
  });

  test('RL is disabled without a trained table, and off explains the thesis setting', () => {
    const modes = MODES.map((m) => (m.id === 'rl' ? { ...m, available: false } : m));
    render(<RepositionPanel session={session('off', modes)} metrics={null} events={[]} onControl={() => {}}
      onWhy={() => {}} currency="$" busy={false} isMock={false} />);
    expect(screen.getByRole('radio', { name: 'RL' })).toBeDisabled();
    expect(screen.getByText(/wait where their last trip ended/)).toBeInTheDocument();
    expect(screen.getByText(/Turn a mode on/)).toBeInTheDocument();
  });
});

describe('Control room with the demo backend', () => {
  test('the mode can be switched; demo mode has no learned table and says it moves no cars', async () => {
    const backend = makeMock();
    renderApp(<Control />, { route: '/control', backend });
    await act(async () => { backend.server.pump(0.2); });
    const panel = await screen.findByTestId('reposition-panel');
    expect(within(panel).getByRole('radio', { name: 'RL' })).toBeDisabled();
    expect(within(panel).getByRole('radio', { name: 'Off' })).toHaveAttribute('aria-checked', 'true');
    await act(async () => { fireEvent.click(within(panel).getByRole('radio', { name: 'Highest demand' })); });
    await screen.findByText(/most forecast demand nearby/);
    expect(within(panel).getByRole('radio', { name: 'Highest demand' })).toHaveAttribute('aria-checked', 'true');
    expect(backend.server.engine.session().reposition.mode).toBe('demand');
    expect(panel).toHaveTextContent('Demo mode moves no cars');
    expect(screen.getByText('Repositioning', { selector: 'span' })).toBeInTheDocument(); // map legend
  });
});

describe('Driver tab while repositioning', () => {
  test('says where the car is heading, why, and that it still takes rides', () => {
    const me = { reposition: { decision_id: 3, from_name: 'Midtown', to_name: 'Times Square', to_zone: 4, km: 1.2, minutes: 6.4, eta_min: 3.2, reason: 'The learned table sent Ramesh K. from Midtown to Times Square.' } };
    render(<RepositionSheet me={me} />);
    const s = screen.getByTestId('reposition-sheet');
    expect(s).toHaveTextContent('Heading to Times Square');
    expect(s).toHaveTextContent('3 min left');
    expect(s).toHaveTextContent('From Midtown · 1.2 km · about 6 min · still taking rides');
    expect(s).toHaveTextContent('The learned table sent');
  });
});
