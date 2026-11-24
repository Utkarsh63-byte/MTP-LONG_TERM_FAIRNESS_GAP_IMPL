import { describe, expect, test, vi } from 'vitest';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { makeMock, renderApp } from '../../test/render';
import Control from '../Control';
import { RepositionDecisionView, RepositionPanel, modelSummary, repositionEvents } from './Reposition';
import { repositionFeatures } from '../../map/CityMap';
import { RepositionSheet } from '../driver/DriverPanels';
import { PERSONA_STATUSES, REPOSITION_EVENTS, REPOSITION_MODES, REPOSITION_MODE_NAMES, TICK_DRIVER_STATUS } from '../../api/contract';
const MODES = [
  { id: 'off', name: 'Off', available: true },
  { id: 'rl', name: 'RL: Q-table', available: true },
  { id: 'dqn', name: 'RL: Double DQN', available: true },
];
const TABLE = { kind: 'qtable', episodes: 40, states_visited: 26485, states_total: 84564 };
const NETWORK = { kind: 'dqn', episodes: 40, parameters: 7431, hidden: [64, 64], transitions: 2370352 };
const session = (mode = 'rl', modes = MODES, model = TABLE) => ({
  city: 'nyc', clock: 'Fri 18:00', t: 1000,
  reposition: { mode, modes, trained: true, model },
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
  test('the contract knows the new status, events and the three modes', () => {
    expect(TICK_DRIVER_STATUS[5]).toBe('repositioning');
    expect(PERSONA_STATUSES).toContain('repositioning');
    expect(REPOSITION_EVENTS).toEqual(['reposition', 'reposition_arrived', 'reposition_stopped']);
    expect(REPOSITION_MODES).toEqual(['off', 'rl', 'dqn']);
    expect(REPOSITION_MODES.map((m) => REPOSITION_MODE_NAMES[m])).toEqual(['Off', 'RL: Q-table', 'RL: Double DQN']);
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
    expect(radios.map((r) => r.textContent)).toEqual(['Off', 'Q-table', 'Double DQN']);
    expect(group.style.gridTemplateColumns).toBe('repeat(3, minmax(0, 1fr))');
    expect(within(group).getByRole('radio', { name: 'Q-table' })).toHaveAttribute('aria-checked', 'true');
    expect(within(group).getByRole('radio', { name: 'Double DQN' })).toHaveAttribute('aria-checked', 'false');
    fireEvent.click(within(group).getByRole('radio', { name: 'Off' }));
    expect(onControl).toHaveBeenCalledWith('reposition', 'off');
    fireEvent.click(within(group).getByRole('radio', { name: 'Double DQN' }));
    expect(onControl).toHaveBeenCalledWith('reposition', 'dqn');
    expect(screen.getByTestId('repo-moving')).toHaveTextContent('7');
    expect(screen.getByTestId('repo-moving')).toHaveTextContent('31 moves started');
    expect(screen.getByTestId('repo-outcomes')).toHaveTextContent('4 cut short by a ride');
    expect(screen.getByTestId('repo-distance')).toHaveTextContent('41.5 km');
    expect(screen.getByTestId('repo-idle')).toHaveTextContent('25.2 min');
    expect(screen.getByTestId('repo-coverage')).toHaveTextContent('93%');
    expect(screen.getByTestId('repo-pickup')).toHaveTextContent('1.84 km');
    expect(screen.getByText('table: 40 episodes · 26,485 states')).toBeInTheDocument();
    expect(screen.getByText(/A learned Q-table decides/)).toBeInTheDocument();
    // only repositioning events, each with a why button
    expect(screen.getByText('reposition text')).toBeInTheDocument();
    expect(screen.queryByText('assigned text')).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole('button', { name: /why/ })[0]);
    expect(onWhy).toHaveBeenCalledWith(9);
    expect(repositionEvents(events)).toHaveLength(2);
  });
  test('the Double DQN mode says what it is and shows its network', () => {
    render(<RepositionPanel session={session('dqn', MODES, NETWORK)} metrics={{ reposition: { ...stats, mode: 'dqn' } }} events={[]}
      onControl={() => {}} onWhy={() => {}} currency="$" busy={false} isMock={false} />);
    expect(screen.getByRole('radio', { name: 'Double DQN' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByText('network: 40 episodes · 7,431 weights')).toBeInTheDocument();
    expect(screen.getByText(/A Double DQN \(a small neural network, trained offline\) decides/)).toBeInTheDocument();
    expect(screen.getByText(/Moves appear here/)).toBeInTheDocument();
  });
  test('learned modes are disabled without a trained model, and off explains the thesis setting', () => {
    const modes = MODES.map((m) => (m.id === 'off' ? m : { ...m, available: false }));
    render(<RepositionPanel session={session('off', modes, null)} metrics={null} events={[]} onControl={() => {}}
      onWhy={() => {}} currency="$" busy={false} isMock={false} />);
    expect(screen.getByRole('radio', { name: 'Q-table' })).toBeDisabled();
    expect(screen.getByRole('radio', { name: 'Double DQN' })).toBeDisabled();
    expect(screen.getByRole('radio', { name: 'Double DQN' })).toHaveAttribute('title', 'RL: Double DQN: not trained for this city');
    expect(screen.getByText(/wait where their last trip ended/)).toBeInTheDocument();
    expect(screen.getByText(/Turn a mode on/)).toBeInTheDocument();
  });
  test('model summaries', () => {
    expect(modelSummary(null)).toBeNull();
    expect(modelSummary(TABLE)).toBe('table: 40 episodes · 26,485 states');
    expect(modelSummary(NETWORK)).toBe('network: 40 episodes · 7,431 weights');
  });
});
const decision = (mode, o = {}) => ({
  id: 5, t: 100, clock: 'Fri 18:05', driver_id: 12, name: 'Ramesh Kumar', group: 0, mode, action: 'move',
  from_zone: 1, from_name: 'Midtown', to_zone: 4, to_name: 'Times Square', km: 1.2, minutes: 6.4,
  reason: mode === 'dqn' ? 'The Double DQN sent Ramesh K. from Midtown to Times Square.' : 'The learned table sent Ramesh K.',
  state: { zone: 1, zone_name: 'Midtown', labels: { time_block: 'weekday 16:00-20:00', demand_gap: 'a better zone near', rate: 'on par', busy: 'on par', hours_left: '3 h or more' } },
  options: [
    { action: 'stay', zone: 1, name: 'Midtown', km: 0, minutes: 0, cost: 0, demand: 12.0, opportunity: 0.2, q: 0.1, visits: mode === 'dqn' ? null : 40, feasible: true, chosen: false },
    { action: 'move', zone: 4, name: 'Times Square', km: 1.2, minutes: 6.4, cost: 4.8, demand: 30.5, opportunity: 0.6, q: 0.42, visits: mode === 'dqn' ? null : 12, feasible: true, chosen: true },
  ],
  outcome: 'moving', ride_id: null, arrive_t: 484, ...o,
});
describe('one repositioning decision', () => {
  test('a Double DQN decision: the network scores every option, no visit counts', async () => {
    const backend = makeMock();
    backend.repositionDecision = vi.fn(async () => decision('dqn'));
    renderApp(<RepositionDecisionView id={5} currency="$" onClose={() => {}} />, { backend });
    const view = await screen.findByTestId('reposition-decision');
    expect(backend.repositionDecision).toHaveBeenCalledWith(5);
    expect(view).toHaveTextContent('The Double DQN sent Ramesh K.');
    expect(view).toHaveTextContent('The Double DQN scores every allowed option with its network');
    expect(view).not.toHaveTextContent('only acts on options seen often enough');
    const rows = within(view).getAllByRole('row').slice(1);
    expect(rows.map((r) => within(r).getAllByRole('cell').at(-1).textContent)).toEqual(['–', '–']);
    expect(rows.map((r) => within(r).getAllByRole('cell').at(-2).textContent)).toEqual(['0.10', '0.42']);
  });
  test('a Q-table decision keeps its visit counts and its own note', async () => {
    const backend = makeMock();
    backend.repositionDecision = vi.fn(async () => decision('rl'));
    renderApp(<RepositionDecisionView id={5} currency="$" onClose={() => {}} />, { backend });
    const view = await screen.findByTestId('reposition-decision');
    expect(view).toHaveTextContent('The RL table only acts on options seen often enough in training.');
    const rows = within(view).getAllByRole('row').slice(1);
    expect(rows.map((r) => within(r).getAllByRole('cell').at(-1).textContent)).toEqual(['40', '12']);
  });
});
describe('Control room with the demo backend', () => {
  test('three modes; demo mode has no learned model and says it moves no cars', async () => {
    const backend = makeMock();
    renderApp(<Control />, { route: '/control', backend });
    await act(async () => { backend.server.pump(0.2); });
    const panel = await screen.findByTestId('reposition-panel');
    expect(within(panel).getAllByRole('radio').map((r) => r.textContent)).toEqual(['Off', 'Q-table', 'Double DQN']);
    expect(within(panel).getByRole('radio', { name: 'Q-table' })).toBeDisabled();
    expect(within(panel).getByRole('radio', { name: 'Double DQN' })).toBeDisabled();
    expect(within(panel).getByRole('radio', { name: 'Off' })).toHaveAttribute('aria-checked', 'true');
    expect(() => backend.server.engine.setReposition('demand')).toThrow(/Unknown repositioning mode/);
    expect(() => backend.server.engine.setReposition('dqn')).toThrow(/no trained repositioning model/);
    expect(() => backend.server.engine.setReposition('rl')).toThrow(/no trained repositioning model/);
    expect(panel).not.toHaveTextContent(/highest demand|random/i);
    expect(panel).toHaveTextContent('Demo mode moves no cars');
    expect(screen.getByText('Repositioning', { selector: 'span' })).toBeInTheDocument(); // map legend
  });
});
describe('Driver tab while repositioning', () => {
  test('says where the car is heading, why, and that it still takes rides', () => {
    const me = { reposition: { decision_id: 3, from_name: 'Midtown', to_name: 'Times Square', to_zone: 4, km: 1.2, minutes: 6.4, eta_min: 3.2, reason: 'The Double DQN sent Ramesh K. from Midtown to Times Square.' } };
    render(<RepositionSheet me={me} />);
    const s = screen.getByTestId('reposition-sheet');
    expect(s).toHaveTextContent('Heading to Times Square');
    expect(s).toHaveTextContent('3 min left');
    expect(s).toHaveTextContent('From Midtown · 1.2 km · about 6 min · still taking rides');
    expect(s).toHaveTextContent('The Double DQN sent');
  });
});
