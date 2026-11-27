import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { BackendProvider } from '../api/backend';
import { createMockBackend } from '../api/mock';

/** Friday 18:00 in Bengaluru (UTC+5:30): the wall clock page tests start their session at. */
export const FRIDAY_6PM_IST = Date.UTC(2026, 10, 20, 12, 30, 0);

/** A mock backend that only moves when the test pumps it. */
export function makeMock(opts = {}) {
  return createMockBackend({ autoStart: false, loadingMs: 0, seed: 3, wallClock: () => FRIDAY_6PM_IST, ...opts });
}
export function renderApp(ui, { route = '/', backend = makeMock(), mode = 'mock' } = {}) {
  const utils = render(
    <BackendProvider backend={backend} mode={mode}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </BackendProvider>,
  );
  return { backend, ...utils };
}
