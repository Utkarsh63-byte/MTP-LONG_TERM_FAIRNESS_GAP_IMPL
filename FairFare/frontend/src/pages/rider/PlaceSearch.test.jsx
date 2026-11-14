import { beforeAll, describe, expect, test, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../../test/render';
import { PlaceSearch, mergeResults, rowSubtitle, rowZone, searchItems, splitByArea, toItem } from './PlaceSearch';

const osm = (name, o = {}) => ({
  name, label: 'Brigade Road, Ashok Nagar, Bengaluru', lat: 12.9728, lon: 77.6067, kind: 'shopping',
  source: 'osm', node_id: 0, zone: 'MG Road', in_area: true, ...o,
});
const answer = (results, online = true) => ({ query: '', city: 'bengaluru', results, online });
const sleep = (ms) => act(() => new Promise((r) => setTimeout(r, ms)));

let geo;
beforeAll(async () => { geo = await makeMock().cityGeo('bengaluru'); });

/** Render the search screen with `search` answered by `respond(q)`. */
function setup(respond, props = {}) {
  const backend = makeMock();
  backend.search = vi.fn((q) => Promise.resolve().then(() => respond(q)));
  const onPick = vi.fn();
  renderApp(
    <PlaceSearch geo={geo} city="bengaluru" cityName="Bengaluru" pickup={{ lat: 12.9716, lon: 77.596, name: 'UB City' }}
      dropoff={null} field="dropoff" onField={() => {}} onPick={onPick} onBack={() => {}} {...props} />,
    { backend },
  );
  const input = screen.getByPlaceholderText(/where to\?/i);
  const type = (v) => fireEvent.change(input, { target: { value: v } });
  return { backend, onPick, type };
}

describe('place search helpers', () => {
  test('local items carry their zone and kind', () => {
    const items = searchItems(geo);
    const forum = items.find((i) => i.name === 'Forum Mall');
    expect(forum).toMatchObject({ kind: 'shopping', zone: 'Koramangala', label: 'Koramangala', in_area: true });
    const zone = items.find((i) => i.name === 'Indiranagar');
    expect(zone).toMatchObject({ kind: 'area', zone: 'Indiranagar', in_area: true });
  });

  test('server results join after the local ones without duplicates', () => {
    const local = searchItems(geo).filter((i) => i.name === 'Forum Mall');
    const remote = [
      { ...osm('Forum Mall'), lat: local[0].lat + 0.0003, lon: local[0].lon, source: 'place', label: 'Koramangala', zone: 'Koramangala' },
      osm('Forum Rex Walk'),
      osm('Forum Rex Walk'), // the same hit twice
    ];
    const merged = mergeResults(local, remote);
    expect(merged.map((i) => i.name)).toEqual(['Forum Mall', 'Forum Rex Walk']);
    expect(merged[1]).toMatchObject({ source: 'osm', zone: 'MG Road' });
    // the same name far away is another place
    const far = mergeResults(local, [{ ...osm('Forum Mall'), lat: 13.2, lon: 77.7 }]);
    expect(far).toHaveLength(2);
  });

  test('results outside the service area are split off', () => {
    const items = [toItem(osm('A')), toItem(osm('B', { in_area: false, zone: null, node_id: null })), toItem(osm('C'))];
    const { inside, outside } = splitByArea(items);
    expect(inside.map((i) => i.name)).toEqual(['A', 'C']);
    expect(outside.map((i) => i.name)).toEqual(['B']);
  });

  test('second line and zone of a row', () => {
    expect(rowSubtitle(toItem(osm('Forum Rex Walk')))).toBe('Brigade Road, Ashok Nagar, Bengaluru');
    expect(rowZone(toItem(osm('Forum Rex Walk')))).toBe('MG Road');
    const place = searchItems(geo).find((i) => i.name === 'Forum Mall');
    expect(rowSubtitle(place)).toBe('Shopping'); // the label is just the zone, shown on its own
    expect(rowZone(place)).toBe('Koramangala');
    const zone = searchItems(geo).find((i) => i.name === 'Indiranagar');
    expect(rowSubtitle(zone)).toBe('Neighbourhood');
    expect(rowZone(zone)).toBeNull();
    expect(rowSubtitle(toItem(osm('Nowhere', { label: '', zone: null, kind: 'place' })))).toBe('Place');
  });
});

describe('PlaceSearch', () => {
  test('local matches show at once, then OpenStreetMap results are merged in', async () => {
    const { backend, type } = setup(() => answer([osm('Forum Rex Walk')]));
    type('forum');
    expect(screen.getByRole('button', { name: /forum mall/i })).toBeInTheDocument();
    expect(screen.getByText(/searching openstreetmap/i)).toBeInTheDocument();
    expect(backend.search).not.toHaveBeenCalled(); // debounced
    const row = await screen.findByRole('button', { name: /forum rex walk/i });
    expect(backend.search).toHaveBeenCalledTimes(1);
    expect(backend.search).toHaveBeenCalledWith('forum', 'bengaluru', 8);
    expect(within(row).getByText('Brigade Road, Ashok Nagar, Bengaluru')).toBeInTheDocument();
    expect(within(row).getByText('MG Road')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /forum mall/i })).toHaveLength(1);
    expect(screen.queryByText(/searching openstreetmap/i)).not.toBeInTheDocument();
  });

  test('typing quickly sends one request; one character stays local', async () => {
    const { backend, type } = setup(() => answer([]));
    type('k');
    await sleep(400);
    expect(backend.search).not.toHaveBeenCalled();
    expect(screen.queryByText(/searching openstreetmap/i)).not.toBeInTheDocument();
    for (const v of ['f', 'fo', 'for', 'foru', 'forum']) type(v);
    await waitFor(() => expect(backend.search).toHaveBeenCalledTimes(1));
    expect(backend.search.mock.calls[0][0]).toBe('forum');
  });

  test('places outside the area are listed apart, greyed out and not selectable', async () => {
    const { onPick, type } = setup(() => answer([
      osm('Kempegowda International Airport', { label: 'Devanahalli, Bengaluru', kind: 'airport', in_area: false, zone: null, node_id: null }),
    ]));
    type('kempegowda');
    const heading = await screen.findByText("Outside FairFare's Bengaluru area");
    const group = heading.closest('section');
    const row = within(group).getByRole('button', { name: /kempegowda international airport/i });
    expect(row).toBeDisabled();
    fireEvent.click(row);
    expect(onPick).not.toHaveBeenCalled();
    expect(screen.getByText(/no place called “kempegowda” in bengaluru/i)).toBeInTheDocument();
  });

  test('says when map search is offline, or when nothing matches', async () => {
    const off = setup(() => answer([], false));
    off.type('forum');
    expect(await screen.findByText(/map search is offline · showing city places/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /forum mall/i })).toBeInTheDocument();
  });

  test('a failed request also counts as offline', async () => {
    const { type } = setup(() => { throw new Error('Cannot reach the FairFare server.'); });
    type('forum');
    expect(await screen.findByText(/map search is offline/i)).toBeInTheDocument();
  });

  test('no match anywhere', async () => {
    const { type } = setup(() => answer([]));
    type('zzzz');
    expect(await screen.findByText('No place called “zzzz” in Bengaluru')).toBeInTheDocument();
  });

  test('a late answer to an older query is ignored', async () => {
    const pending = {};
    const backend = setup((q) => new Promise((res) => { pending[q] = res; }));
    backend.type('fo');
    await waitFor(() => expect(pending.fo).toBeTruthy());
    backend.type('forum');
    await waitFor(() => expect(pending.forum).toBeTruthy());
    await act(async () => { pending.forum(answer([osm('Forum Rex Walk')])); });
    expect(await screen.findByRole('button', { name: /forum rex walk/i })).toBeInTheDocument();
    await act(async () => { pending.fo(answer([osm('Fort Stale Place')])); });
    expect(screen.queryByText('Fort Stale Place')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /forum rex walk/i })).toBeInTheDocument();
  });

  test('picking an OpenStreetMap result sends its point and name', async () => {
    const { onPick, type } = setup(() => answer([osm('Forum Rex Walk')]));
    type('forum');
    fireEvent.click(await screen.findByRole('button', { name: /forum rex walk/i }));
    expect(onPick).toHaveBeenCalledWith({ lat: 12.9728, lon: 77.6067, name: 'Forum Rex Walk' });
  });
});
