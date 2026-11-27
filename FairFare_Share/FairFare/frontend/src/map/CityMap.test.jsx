import { afterEach, describe, expect, test } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { makeMock, renderApp } from '../test/render';
import { BackendProvider } from '../api/backend';
import { CityMap } from './CityMap';

/** The maplibre stand-in created for the rendered CityMap. */
async function mapOf(el) {
  let map;
  await waitFor(() => {
    map = (globalThis.__maps || []).find((m) => el.contains(m.getContainer()));
    expect(map).toBeTruthy();
  });
  return map;
}

afterEach(() => { globalThis.__maps = []; });

describe('CityMap basemap and attribution', () => {
  test('the OpenStreetMap / OpenFreeMap attribution stays on, as a compact control', async () => {
    renderApp(<CityMap theme="light" />);
    const map = await mapOf(screen.getByTestId('city-map'));
    expect(map.options.attributionControl).toEqual({ compact: true });
  });

  test('map controls sit above the bottom sheet so the attribution is not covered', async () => {
    renderApp(<CityMap theme="light" padding={{ top: 120, bottom: 312, left: 40, right: 40 }} />);
    const el = screen.getByTestId('city-map');
    expect(el.style.getPropertyValue('--ff-ctrl-bottom')).toBe('312px');
    await mapOf(el);
  });

  test('without padding the controls stay in the corner', () => {
    renderApp(<CityMap theme="dark" />);
    expect(screen.getByTestId('city-map').style.getPropertyValue('--ff-ctrl-bottom')).toBe('0px');
  });

  test('a sprite image the basemap style lacks gets a blank stand-in, but never our car icons', async () => {
    renderApp(<CityMap theme="dark" />);
    const map = await mapOf(screen.getByTestId('city-map'));
    // maplibre asks the resolver before it warns about a missing image
    expect(typeof map.missingImageResolver).toBe('function');
    await map.missingImageResolver('wood-pattern'); // OpenFreeMap dark asks for it
    expect(map.hasImage('wood-pattern')).toBe(true);
    expect(map.images['wood-pattern']).toMatchObject({ width: 1, height: 1 });
    await map.missingImageResolver('car-0'); // drawn by addCarImages, not stubbed
    expect(map.hasImage('car-0')).toBe(false);
  });
});

describe('CityMap taps', () => {
  test('a click on the map reports the point; without a handler nothing happens', async () => {
    const taps = [];
    const backend = makeMock();
    const wrapper = ({ children }) => <BackendProvider backend={backend} mode="mock">{children}</BackendProvider>;
    const { rerender } = render(<CityMap theme="light" onMapClick={(p) => taps.push(p)} />, { wrapper });
    const el = screen.getByTestId('city-map');
    expect(el).toHaveClass('ff-map-pick');
    const map = await mapOf(el);
    map.fire('click', { lngLat: { lng: 77.6113, lat: 12.9346 } });
    expect(taps).toEqual([{ lat: 12.9346, lon: 77.6113 }]);
    rerender(<CityMap theme="light" />);
    expect(screen.getByTestId('city-map')).not.toHaveClass('ff-map-pick');
    map.fire('click', { lngLat: { lng: 77.6, lat: 12.97 } });
    expect(taps).toHaveLength(1);
  });
});
