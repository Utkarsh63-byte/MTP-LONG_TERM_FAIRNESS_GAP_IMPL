import { beforeAll, describe, expect, test, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { makeMock, renderApp } from '../../test/render';
import {
  PlaceSearch, rankedList, rowState, rowSubtitle, rowZone, searchItems, serverRank, toItem,
} from './PlaceSearch';

// SearchResult as the server sends it (CONTRACTS 7)
const osm = (name, o = {}) => ({
  name, label: 'Brigade Road, Ashok Nagar, Bengaluru', lat: 12.9728, lon: 77.6067, kind: 'shopping',
  source: 'osm', node_id: 0, zone: 'MG Road', in_area: true, outside_km: 0, can_pickup: true, can_dropoff: true, ...o,
});
const outside = (name, km, o = {}) => osm(name, {
  label: 'Karnataka', lat: 13.2, lon: 77.7, in_area: false, zone: null, node_id: null,
  outside_km: km, can_pickup: false, can_dropoff: km <= 30, ...o,
});
const answer = (results, online = true) => ({ query: '', city: 'bengaluru', results, online });
const sleep = (ms) => act(() => new Promise((r) => setTimeout(r, ms)));
const names = (items) => items.map((i) => i.name);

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
  const input = screen.getByPlaceholderText(props.field === 'pickup' ? /pickup location/i : /where to\?/i);
  const type = (v) => fireEvent.change(input, { target: { value: v } });
  return { backend, onPick, type };
}
const rows = () => screen.getAllByTestId('place-row');
const rowNamed = (name) => rows().find((r) => within(r).queryByText(name, { selector: '[data-name]' }));

describe('place search helpers', () => {
  test('local items carry their zone and kind, and can be a pickup or a drop-off', () => {
    const items = searchItems(geo);
    const forum = items.find((i) => i.name === 'Forum Mall');
    expect(forum).toMatchObject({ kind: 'shopping', zone: 'Koramangala', label: 'Koramangala', in_area: true, can_pickup: true, can_dropoff: true, outside_km: 0 });
    const zone = items.find((i) => i.name === 'Indiranagar');
    expect(zone).toMatchObject({ kind: 'area', zone: 'Indiranagar', in_area: true });
  });

  test('server results keep the server order', () => {
    const remote = [osm('Forum'), outside('Forum Hills', 6.2), osm('Forum Rex Walk'), outside('Forum Valley', 312)];
    expect(names(rankedList([], remote, 'forum'))).toEqual(['Forum', 'Forum Hills', 'Forum Rex Walk', 'Forum Valley']);
  });

  test('local matches the server left out join the list at their rank', () => {
    // server rank: exact name, then starts with, then the rest; inside the area, then a drop-off, then too far
    expect(serverRank(toItem(osm('Forum')), 'forum')).toEqual([0, 0]);
    expect(serverRank(toItem(osm('Forum Mall')), 'Forum')).toEqual([1, 0]);
    expect(serverRank(toItem(outside('Forum Hills', 6.2)), 'forum')).toEqual([1, 1]);
    expect(serverRank(toItem(outside('Old Forum', 312)), 'forum')).toEqual([2, 2]);
    const local = searchItems(geo).filter((i) => i.name === 'Forum Mall');
    const remote = [osm('Forum'), osm('Forum Rex Walk'), outside('Forum Hills', 6.2), osm('Old Forum Road')];
    expect(names(rankedList(local, remote, 'forum'))).toEqual(['Forum', 'Forum Rex Walk', 'Forum Mall', 'Forum Hills', 'Old Forum Road']);
    // before the server answers, the local matches are the list
    expect(names(rankedList(local, [], 'forum'))).toEqual(['Forum Mall']);
  });

  test('the same place twice is listed once', () => {
    const local = searchItems(geo).filter((i) => i.name === 'Forum Mall');
    const near = { ...osm('Forum Mall'), lat: local[0].lat + 0.0003, lon: local[0].lon, source: 'place', label: 'Koramangala', zone: 'Koramangala' };
    const twin = { ...osm('Forum Rex Walk'), lat: 12.99 }; // same name and label, 2 km away
    expect(names(rankedList(local, [near, osm('Forum Rex Walk'), twin], 'forum'))).toEqual(['Forum Mall', 'Forum Rex Walk']);
    // the same name far away with another label is another place
    expect(rankedList(local, [{ ...osm('Forum Mall'), lat: 13.2, lon: 77.7, label: 'Hoskote' }], 'forum')).toHaveLength(2);
  });

  test('what a row allows for the pickup and for the drop-off', () => {
    const inside = toItem(osm('Forum Rex Walk'));
    const near = toItem(outside('Kempegowda International Airport', 6.24));
    const far = toItem(outside('Mysore Palace', 312.4));
    expect(rowState(inside, 'pickup', 'Bengaluru')).toEqual({ selectable: true, note: null, badge: null });
    expect(rowState(near, 'pickup', 'Bengaluru')).toEqual({ selectable: false, note: "Pickups only inside FairFare's Bengaluru area", badge: null });
    expect(rowState(inside, 'dropoff', 'Bengaluru')).toEqual({ selectable: true, note: null, badge: null });
    expect(rowState(near, 'dropoff', 'Bengaluru')).toEqual({ selectable: true, note: null, badge: '6.2 km outside the area' });
    expect(rowState(far, 'dropoff', 'Bengaluru')).toEqual({ selectable: false, note: 'Too far: 312 km outside the area', badge: null });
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
  test('local matches show at once, then the server list in the server order', async () => {
    const { backend, type } = setup(() => answer([osm('Forum Rex Walk'), outside('Forum Hills', 6.2)]));
    type('forum');
    expect(screen.getByRole('button', { name: /forum mall/i })).toBeInTheDocument();
    expect(screen.getByText(/searching openstreetmap/i)).toBeInTheDocument();
    expect(backend.search).not.toHaveBeenCalled(); // debounced
    const row = await screen.findByRole('button', { name: /forum rex walk/i });
    expect(backend.search).toHaveBeenCalledTimes(1);
    expect(backend.search).toHaveBeenCalledWith('forum', 'bengaluru', 8);
    expect(within(row).getByText('Brigade Road, Ashok Nagar, Bengaluru')).toBeInTheDocument();
    expect(within(row).getByText('MG Road')).toBeInTheDocument();
    // one list: Forum Rex Walk, then the local Forum Mall (same rank, after the server's), then Forum Hills
    expect(rows().map((r) => r.querySelector('[data-name]').textContent)).toEqual(['Forum Rex Walk', 'Forum Mall', 'Forum Hills']);
    expect(screen.queryByText(/searching openstreetmap/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: /outside/i })).not.toBeInTheDocument();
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

  test('drop-off: a place outside the area can be picked and says how far out; one too far cannot', async () => {
    const { onPick, type } = setup(() => answer([
      outside('Kempegowda International Airport', 6.24, { kind: 'airport', label: 'Devanahalli, Bengaluru', lat: 13.1986, lon: 77.7066 }),
      outside('Mysore Palace', 312.4, { kind: 'landmark', label: 'Mysuru, Karnataka' }),
    ]));
    type('palace airport');
    const airport = await screen.findByRole('button', { name: /kempegowda international airport/i });
    expect(airport).toBeEnabled();
    expect(within(airport).getByText('6.2 km outside the area')).toBeInTheDocument();
    fireEvent.click(airport);
    expect(onPick).toHaveBeenCalledWith({ lat: 13.1986, lon: 77.7066, name: 'Kempegowda International Airport' });
    const palace = screen.getByRole('button', { name: /mysore palace/i });
    expect(palace).toBeDisabled();
    expect(within(palace).getByText('Too far: 312 km outside the area')).toBeInTheDocument();
    onPick.mockClear();
    fireEvent.click(palace);
    expect(onPick).not.toHaveBeenCalled();
  });

  test('pickup: only places inside the area can be picked', async () => {
    const { onPick, type } = setup(() => answer([
      osm('Forum Rex Walk'),
      outside('Kempegowda International Airport', 6.24, { kind: 'airport' }),
    ]), { field: 'pickup' });
    type('forum airport');
    const airport = await screen.findByRole('button', { name: /kempegowda international airport/i });
    expect(airport).toBeDisabled();
    expect(within(airport).getByText("Pickups only inside FairFare's Bengaluru area")).toBeInTheDocument();
    expect(within(airport).queryByText(/outside the area/)).not.toBeInTheDocument();
    fireEvent.click(airport);
    expect(onPick).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /forum rex walk/i }));
    expect(onPick).toHaveBeenCalledWith({ lat: 12.9728, lon: 77.6067, name: 'Forum Rex Walk' });
  });

  test('says when OpenStreetMap does not answer, and lists the city places', async () => {
    const off = setup(() => answer([], false));
    off.type('forum');
    expect(await screen.findByText("OpenStreetMap is not answering: showing FairFare's Bengaluru places only")).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /forum mall/i })).toBeInTheDocument();
  });

  test('a failed request also counts as offline', async () => {
    const { type } = setup(() => { throw new Error('Cannot reach the FairFare server.'); });
    type('forum');
    expect(await screen.findByText(/openstreetmap is not answering/i)).toBeInTheDocument();
  });

  test('no match anywhere', async () => {
    const { type } = setup(() => answer([]));
    type('zzzz');
    expect(await screen.findByText('No place called “zzzz” was found')).toBeInTheDocument();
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

  test('with nothing typed, the city places are listed under their own heading', () => {
    setup(() => answer([]));
    expect(screen.getByText('Places in Bengaluru')).toBeInTheDocument();
    expect(rowNamed('UB City')).toBeTruthy();
  });
});
