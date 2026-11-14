import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { BackendProvider } from '../api/backend';
import { createMockBackend } from '../api/mock';

/** A mock backend that only moves when the test pumps it. */
export function makeMock(opts = {}) {
  return createMockBackend({ autoStart: false, loadingMs: 0, seed: 3, ...opts });
}

export function renderApp(ui, { route = '/', backend = makeMock(), mode = 'mock' } = {}) {
  const utils = render(
    <BackendProvider backend={backend} mode={mode}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </BackendProvider>,
  );
  return { backend, ...utils };
}
