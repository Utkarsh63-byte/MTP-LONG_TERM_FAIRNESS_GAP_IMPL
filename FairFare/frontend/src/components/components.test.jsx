import { describe, expect, test, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { DecisionView } from './DecisionSheet';
import { ScoreBar } from './ScoreBar';
import { PhoneFrame } from './PhoneFrame';
import { CountdownRing } from './CountdownRing';
import { Stars } from './Stars';
import { ErrorBox } from './ErrorBox';
import { Avatar } from './Avatar';

const cand = (o) => ({
  driver_id: 1, name: 'Ramesh Kumar', group: 0, pickup_km: 1.9, pickup_min: 6.2,
  value: 40.3, pay_penalty: -7.5, access_penalty: 0.6, future: 2.1, score: 49.3,
  hours_week: 56, rate: 78, pay_rate: 131, busy_share: 0.64, chosen: false, ...o,
});
const decision = {
  id: 12, t: 410430, clock: 'Fri 18:00', ride_id: 1001, algorithm: 'ours',
  algorithm_name: 'FairFare (hours-aware fairness)', chosen_driver_id: 1, chosen_name: 'Ramesh Kumar',
  candidates: [
    cand({ chosen: true }),
    cand({ driver_id: 2, name: 'Suresh Gowda', group: 1, pickup_km: 1.2, rate: 142, pay_rate: 176, hours_week: 10, value: 61.1, pay_penalty: 32.8, access_penalty: 1.5, future: 0, score: 26.8 }),
    cand({ driver_id: 3, name: 'Mohan Rao', group: 1, pickup_km: 3.5, rate: 52, pay_rate: 96, hours_week: 12, value: 1.3, pay_penalty: -1.1, access_penalty: -0.2, future: 0, score: 2.6 }),
  ],
  counterfactual: {
    algorithm: 'kang', algorithm_name: 'Old rule: Kang et al. 2024 (equal weekly totals)',
    chosen_driver_id: 2, chosen_name: 'Suresh Gowda', candidates: [],
  },
  explanation: 'FairFare sent Ramesh Kumar instead of Suresh Gowda: the main reason is a lower pay per hour so far.',
};

describe('DecisionView', () => {
  test('renders every candidate, the explanation and the counterfactual', () => {
    render(<DecisionView decision={decision} currency="₹" />);
    const table = screen.getByRole('table');
    expect(within(table).getByText('Ramesh Kumar')).toBeInTheDocument();
    expect(within(table).getByText('Suresh Gowda')).toBeInTheDocument();
    expect(within(table).getByText('Mohan Rao')).toBeInTheDocument();
    expect(screen.getByText(decision.explanation)).toBeInTheDocument();
    expect(screen.getByText(/The old rule would have chosen/)).toHaveTextContent('Suresh Gowda');
    const chosenRow = within(table).getByText('Ramesh Kumar').closest('tr');
    expect(chosenRow).toHaveAttribute('data-chosen', 'true');
    expect(screen.getAllByTestId('score-bar')).toHaveLength(3);
  });

  test('columns: pickup, value per hour, pay per hour, hours and the score', () => {
    render(<DecisionView decision={decision} currency="₹" />);
    const table = screen.getByRole('table');
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Pickup', 'Value/h', 'Pay/h', 'Hours', 'Score']);
    const numbers = within(table).getAllByTestId('candidate-numbers');
    expect(numbers).toHaveLength(3);
    expect(within(numbers[0]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['1.9 km', '₹78/h', '₹131/h', '56.0 h', '49.3']);
    expect(within(numbers[1]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['1.2 km', '₹142/h', '₹176/h', '10.0 h', '26.8']);
    expect(numbers[0]).toHaveAttribute('data-chosen', 'true');
    expect(numbers[1]).toHaveAttribute('data-chosen', 'false');
  });

  test('under the title, one line says what the score and the value are', () => {
    render(<DecisionView decision={decision} currency="₹" />);
    expect(screen.getByText(
      "Score = value − pay penalty − access penalty + future value. Value is the trip's worth minus the empty drive to the pickup; it is a dispatch score, not the driver's pay.",
    )).toBeInTheDocument();
    expect(screen.getAllByText(/^(Value|Pay penalty|Access penalty|Future value)$/).map((x) => x.textContent))
      .toEqual(['Value', 'Pay penalty', 'Access penalty', 'Future value']);
  });

  test('an older server without pay per hour shows a dash, never "undefined"', () => {
    const old = { ...decision, candidates: decision.candidates.map(({ pay_rate, ...c }) => c) };
    render(<DecisionView decision={old} currency="₹" />);
    const numbers = screen.getAllByTestId('candidate-numbers');
    expect(within(numbers[0]).getAllByRole('cell')[2]).toHaveTextContent('–');
    expect(document.body.textContent).not.toMatch(/undefined|NaN/);
  });

  test('says when the old rule agrees', () => {
    const same = { ...decision, counterfactual: { ...decision.counterfactual, chosen_driver_id: 1, chosen_name: 'Ramesh Kumar' } };
    render(<DecisionView decision={same} currency="₹" />);
    expect(screen.getByText(/would have chosen the same driver/)).toBeInTheDocument();
  });

  test('names FairFare when the session runs the old rule', () => {
    const flipped = {
      ...decision, algorithm: 'kang',
      counterfactual: { ...decision.counterfactual, algorithm: 'ours', algorithm_name: 'FairFare (hours-aware fairness)', chosen_driver_id: 3, chosen_name: 'Mohan Rao' },
    };
    render(<DecisionView decision={flipped} currency="₹" />);
    expect(screen.getByText(/FairFare would have chosen/)).toHaveTextContent('Mohan Rao');
  });

  test('no counterfactual, no candidates', () => {
    render(<DecisionView decision={{ ...decision, candidates: [], counterfactual: null }} currency="$" />);
    expect(screen.getByText(/No other driver was in reach/)).toBeInTheDocument();
  });

  test('no decision is marked as a demo-focus decision, even from an older server', () => {
    render(<DecisionView decision={{ ...decision, spotlight: true }} currency="₹" />);
    expect(screen.queryByText('Demo focus')).not.toBeInTheDocument();
    expect(screen.queryByText(/competed for this ride|spotlight/i)).not.toBeInTheDocument();
  });
});

describe('small components', () => {
  test('score bar splits the score into its parts', () => {
    render(<ScoreBar value={40} pay={-7.5} access={0.6} future={2} scale={60} />);
    const bar = screen.getByTestId('score-bar');
    expect(bar.querySelectorAll('[data-part]').length).toBe(5);
    expect(bar.querySelector('[data-part="rider"]').style.width).toBe('0%');
    expect(bar).toHaveAttribute('aria-label', 'value 40.0, pay penalty -7.5, access penalty 0.6, future value 2.0, score 48.9');
  });
  test("score bar: FairFare + riders' rider term is a fifth part of the score", () => {
    render(<ScoreBar value={-4} pay={2} access={1} future={0} rider={30} scale={{ neg: 7, pos: 30 }} />);
    const bar = screen.getByTestId('score-bar');
    expect(bar.querySelector('[data-part="rider"]').style.width).not.toBe('0%');
    expect(bar).toHaveAttribute('aria-label', 'value -4.0, pay penalty 2.0, access penalty 1.0, future value 0.0, rider term 30.0, score 23.0');
  });

  test('phone frame wraps its screen', () => {
    render(<PhoneFrame clock="Fri 18:04"><p>screen</p></PhoneFrame>);
    expect(screen.getByText('screen')).toBeInTheDocument();
    expect(screen.getByText('18:04')).toBeInTheDocument();
  });

  test('countdown ring shows whole seconds left', () => {
    render(<CountdownRing seconds={12.3} total={15} />);
    expect(screen.getByText('13')).toBeInTheDocument();
  });

  test('stars can be picked', () => {
    const onChange = vi.fn();
    render(<Stars value={0} onChange={onChange} />);
    fireEvent.click(screen.getByRole('button', { name: '4 stars' }));
    expect(onChange).toHaveBeenCalledWith(4);
  });

  test('error box shows the message and retries', () => {
    const retry = vi.fn();
    render(<ErrorBox error={new Error('There is no ride 12.')} onRetry={retry} />);
    expect(screen.getByText('There is no ride 12.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /try again/i }));
    expect(retry).toHaveBeenCalled();
  });

  test('avatar shows initials', () => {
    render(<Avatar name="Ramesh Kumar" />);
    expect(screen.getByText('RK')).toBeInTheDocument();
  });
});
