import { afterEach, describe, expect, test } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { useSize } from './useSize';

// A ResizeObserver that reports what a browser would for a sheet with
// 10 px + 36 px of vertical padding: the content box is 46 px shorter.
const Real = globalThis.ResizeObserver;
afterEach(() => { globalThis.ResizeObserver = Real; });
function observerReporting(entry) {
  globalThis.ResizeObserver = class {
    constructor(cb) { this.cb = cb; }
    observe(el) { this.cb([{ target: el, ...entry }]); }
    unobserve() {}
    disconnect() {}
  };
}

function Probe({ opts }) {
  const [ref, size] = useSize(opts);
  return <div ref={ref} data-testid="probe">{`${size.width}x${size.height}`}</div>;
}

describe('useSize', () => {
  const entry = { contentRect: { width: 350, height: 404 }, borderBoxSize: [{ inlineSize: 390, blockSize: 450 }] };

  test('measures the content box by default (charts)', () => {
    observerReporting(entry);
    render(<Probe opts={{}} />);
    expect(screen.getByTestId('probe')).toHaveTextContent('350x404');
  });

  test('measures the border box when asked: a bottom sheet with its padding', () => {
    observerReporting(entry);
    render(<Probe opts={{ box: 'border' }} />);
    expect(screen.getByTestId('probe')).toHaveTextContent('390x450');
  });

  test('a browser without borderBoxSize falls back to the content box', async () => {
    observerReporting({ contentRect: { width: 350, height: 404 } });
    render(<Probe opts={{ box: 'border' }} />);
    await act(async () => {});
    expect(screen.getByTestId('probe')).toHaveTextContent('350x404');
  });
});
