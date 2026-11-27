import { describe, expect, test, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { useLocation } from 'react-router-dom';
import { makeMock, renderApp } from '../../test/render';
import { fmtHours, fmtRate, plural } from '../../lib/format';
import Driver from '../Driver';
import { DriverPicker, filterDrivers, sortDrivers, STATUS_LABEL } from './DriverPicker';

const row = (o) => ({
  id: 1, name: 'Ravi K.', group: 0, group_name: 'full-time', status: 'idle', online: true, manual: false,
  persona: false, zone: 'MG Road', hours_week: 30, pay_week: 3000, pay_rate: 100, trips: 20,
  car: 'Toyota Etios', rating: 4.8, ...o,
});

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.search}</output>;
}

async function openPicker(route = '/driver') {
  const backend = makeMock();
  const s = await backend.session();
  const utils = renderApp(<><Driver /><Where /></>, { route, backend });
  await screen.findByRole('tab', { name: /ramesh/i });
  fireEvent.click(screen.getByRole('tab', { name: 'All drivers' }));
  const dialog = await screen.findByRole('dialog', { name: 'Choose a driver' });
  await within(dialog).findAllByTestId('driver-row');
  return { ...utils, backend, s, dialog };
}

const rowsIn = (el) => within(el).getAllByTestId('driver-row');

describe('driver list helpers', () => {
  test('online drivers first, then by name', () => {
    const list = [
      row({ id: 1, name: 'Zahir B.', online: true }),
      row({ id: 2, name: 'Arun C.', online: false, status: 'offline' }),
      row({ id: 3, name: 'Basu D.', online: true, status: 'on_trip' }),
      row({ id: 4, name: 'Abdul E.', online: false, status: 'offline' }),
    ];
    expect(sortDrivers(list).map((d) => d.name)).toEqual(['Basu D.', 'Zahir B.', 'Abdul E.', 'Arun C.']);
  });

  test('filters by chip and by name, area or car', () => {
    const list = [
      row({ id: 1, name: 'Ravi K.', group: 0, zone: 'MG Road', car: 'Toyota Etios' }),
      row({ id: 2, name: 'Imran S.', group: 1, zone: 'Ulsoor', car: 'Honda Amaze', online: false, status: 'offline' }),
      row({ id: 3, name: 'Kiran M.', group: 2, zone: 'Hebbal', car: 'Maruti Suzuki Dzire' }),
    ];
    const ids = (f, q = '') => filterDrivers(list, { filter: f, query: q }).map((d) => d.id);
    expect(ids('all')).toEqual([1, 2, 3]);
    expect(ids('online')).toEqual([1, 3]);
    expect(ids('ft')).toEqual([1]);
    expect(ids('pt')).toEqual([2]);
    expect(ids('mid')).toEqual([3]);
    expect(ids('all', 'imran')).toEqual([2]);
    expect(ids('all', 'hebbal')).toEqual([3]);
    expect(ids('all', 'honda')).toEqual([2]);
    expect(ids('online', 'honda')).toEqual([]);
  });

  test('status labels', () => {
    expect(STATUS_LABEL).toEqual({ offline: 'Offline', idle: 'Idle', offered: 'Offered', to_pickup: 'To pickup', on_trip: 'On trip' });
  });
});

describe('Driver: the segmented control', () => {
  test('three demo drivers and "All", equal segments of one control', async () => {
    renderApp(<Driver />, { route: '/driver' });
    const ramesh = await screen.findByRole('tab', { name: /ramesh/i });
    const tabs = within(screen.getByRole('tablist', { name: /drive as/i })).getAllByRole('tab');
    expect(tabs.map((t) => t.textContent)).toEqual(['Ramesh', 'Suresh', 'Mohan', 'All']);
    expect(tabs[3]).toHaveAccessibleName('All drivers');
    expect(tabs[3]).toHaveAttribute('aria-haspopup', 'dialog');
    expect(ramesh).toHaveAttribute('aria-selected', 'true');
    expect(tabs[3]).toHaveAttribute('aria-selected', 'false');
    // one shape for all four: same height and radius classes
    const shape = (t) => t.className.split(/\s+/).filter((c) => /^(h-|rounded|px-|text-\[)/.test(c)).sort().join(' ');
    expect(new Set(tabs.map(shape)).size).toBe(1);
    expect(screen.getByRole('tablist', { name: /drive as/i }).style.gridTemplateColumns).toBe('repeat(4, minmax(0, 1fr))');
  });
});

describe('Driver: choose any driver', () => {
  test('the sheet lists every driver, the demo drivers pinned on top', async () => {
    const { backend, s, dialog } = await openPicker();
    const all = await backend.drivers();
    expect(within(dialog).getByRole('heading', { name: 'Choose a driver' })).toBeInTheDocument();
    expect(within(dialog).getByText(`${all.length} drivers · ${all.filter((d) => d.online).length} online now`)).toBeInTheDocument();
    const demo = within(dialog).getByRole('region', { name: 'Demo drivers' });
    const demoRows = rowsIn(demo);
    expect(demoRows.map((r) => within(r).getByTestId('driver-name').textContent))
      .toEqual(s.persona_ids.map((id) => all.find((d) => d.id === id).name));
    for (const r of demoRows) expect(within(r).getByText('Demo')).toBeInTheDocument();
    const rest = within(dialog).getByRole('region', { name: 'All other drivers' });
    expect(rowsIn(rest)).toHaveLength(all.length - 3);
    // a row: status, zone, car, hours this week, pay per hour, trips
    const d = all.find((x) => !x.persona && x.online);
    const r = within(rest).getAllByTestId('driver-row').find((x) => within(x).getByTestId('driver-name').textContent === d.name);
    expect(within(r).getByText(STATUS_LABEL[d.status])).toBeInTheDocument();
    expect(r).toHaveTextContent(`${d.zone} · ${d.car}`);
    expect(r).toHaveTextContent(`${fmtHours(d.hours_week)} this week · pay ${fmtRate(d.pay_rate, '₹')} · ${plural(d.trips, 'trip')}`);
    // online first, then by name
    const restRows = all.filter((x) => !x.persona);
    const names = rowsIn(rest).map((x) => within(x).getByTestId('driver-name').textContent);
    expect(names).toEqual(sortDrivers(restRows).map((x) => x.name));
  });

  test('the driver open in this tab is marked "Driving now", on its own line so the name stays whole', async () => {
    const { s, dialog } = await openPicker();
    const demo = within(dialog).getByRole('region', { name: 'Demo drivers' });
    const [first, second] = rowsIn(demo);
    expect(within(first).getByText('Driving now')).toBeInTheDocument();
    expect(first).toHaveAttribute('aria-current', 'true');
    expect(within(first).getByTestId('driver-name').parentElement).not.toHaveTextContent('Driving now');
    expect(within(first).getByTestId('driver-name').parentElement).toHaveTextContent('Demo');
    expect(within(second).queryByText('Driving now')).not.toBeInTheDocument();
    expect(s.persona_ids[0]).toBeDefined();
  });

  test('the filter chips scroll sideways with a fade at the edge', async () => {
    const { dialog } = await openPicker();
    const chips = within(dialog).getByRole('radiogroup', { name: 'Show' });
    expect(chips).toHaveClass('overflow-x-auto');
    expect(chips.className).toMatch(/mask-image/);
  });

  test('filter chips and the search box', async () => {
    const { backend, dialog } = await openPicker();
    const all = await backend.drivers();
    fireEvent.click(within(dialog).getByRole('radio', { name: /^part-time/i }));
    const pt = all.filter((d) => d.group === 1);
    expect(rowsIn(dialog)).toHaveLength(pt.length);
    fireEvent.click(within(dialog).getByRole('radio', { name: /^online/i }));
    for (const r of rowsIn(dialog)) expect(within(r).queryByText('Offline')).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('radio', { name: /^all/i }));
    const target = all.find((d) => !d.persona);
    fireEvent.change(within(dialog).getByRole('searchbox', { name: /search drivers/i }), { target: { value: target.name } });
    expect(rowsIn(dialog).map((r) => within(r).getByTestId('driver-name').textContent)).toContain(target.name);
    fireEvent.change(within(dialog).getByRole('searchbox', { name: /search drivers/i }), { target: { value: 'zzzz' } });
    expect(within(dialog).queryAllByTestId('driver-row')).toHaveLength(0);
    expect(within(dialog).getByText('No driver matches “zzzz”')).toBeInTheDocument();
  });

  test('picking a fleet driver sets ?id, closes the sheet and names the driver in the control', async () => {
    const { backend, dialog } = await openPicker();
    const all = await backend.drivers();
    const target = all.find((d) => !d.persona && d.online);
    const r = rowsIn(dialog).find((x) => within(x).getByTestId('driver-name').textContent === target.name);
    fireEvent.click(r);
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Choose a driver' })).not.toBeInTheDocument());
    expect(screen.getByTestId('where')).toHaveTextContent(`?id=${target.id}`);
    const tabs = within(screen.getByRole('tablist', { name: /drive as/i })).getAllByRole('tab');
    await waitFor(() => expect(tabs[3]).toHaveTextContent(target.name.split(' ')[0]));
    expect(tabs[3]).toHaveAttribute('aria-selected', 'true');
    expect(tabs[3]).toHaveAccessibleName(`${target.name}: choose another driver`);
    expect(tabs[0]).toHaveAttribute('aria-selected', 'false');
    // this tab now drives that driver: it is manual on the server
    await waitFor(async () => expect((await backend.driver(target.id)).manual).toBe(true));
    // the demo drivers stay one tap away
    const suresh = (await backend.session()).persona_ids[1];
    fireEvent.click(tabs[1]);
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent(`?id=${suresh}`));
    expect(tabs[3]).toHaveTextContent('All');
  });
});

describe('DriverPicker on its own', () => {
  test('refreshes the list while open and closes on Escape', async () => {
    const backend = makeMock();
    const drivers = vi.spyOn(backend, 'drivers');
    const onClose = vi.fn();
    renderApp(<DriverPicker currentId={null} personaIds={[]} currency="₹" onSelect={() => {}} onClose={onClose} refreshMs={40} />, { backend });
    await screen.findAllByTestId('driver-row');
    await waitFor(() => expect(drivers.mock.calls.length).toBeGreaterThanOrEqual(3));
    await act(async () => { fireEvent.keyDown(window, { key: 'Escape' }); });
    expect(onClose).toHaveBeenCalled();
  });

  test('says so when the list cannot load', async () => {
    const backend = makeMock();
    backend.drivers = vi.fn(() => Promise.reject(new Error('Cannot reach the FairFare server.')));
    renderApp(<DriverPicker currentId={null} personaIds={[]} currency="₹" onSelect={() => {}} onClose={() => {}} />, { backend });
    expect(await screen.findByText('Could not load the drivers')).toBeInTheDocument();
    expect(screen.getByText('Cannot reach the FairFare server.')).toBeInTheDocument();
  });
});
