import { useLayoutEffect, useState } from 'react';

/** Width and height of a ResizeObserver entry: the content box, or the border box (padding included). */
export function entrySize(entry, box = 'content') {
  const r = entry?.contentRect;
  if (box === 'border') {
    const b = Array.isArray(entry?.borderBoxSize) ? entry.borderBoxSize[0] : entry?.borderBoxSize;
    if (b && Number.isFinite(b.blockSize)) return { width: b.inlineSize, height: b.blockSize };
    const t = entry?.target;
    if (t && (t.offsetWidth || t.offsetHeight)) return { width: t.offsetWidth, height: t.offsetHeight };
  }
  return r ? { width: r.width, height: r.height } : null;
}

/**
 * Width and height of an element, kept up to date with a ResizeObserver.
 * Returns a callback ref, so a remounted element (a new sheet) is observed too.
 * The last size is kept while no element is mounted. `box: 'border'` measures
 * with the padding (a bottom sheet's full height), the default the content box.
 */
export function useSize(fixed = {}) {
  const [el, setEl] = useState(null);
  const [size, setSize] = useState({ width: fixed.width ?? 0, height: fixed.height ?? 0 });
  const box = fixed.box ?? 'content';
  useLayoutEffect(() => {
    if (fixed.width != null && fixed.height != null) return undefined;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver((entries) => {
      const r = entrySize(entries[0], box);
      if (!r || (r.width === 0 && r.height === 0)) return;
      setSize((s) => (Math.abs(s.width - r.width) < 0.5 && Math.abs(s.height - r.height) < 0.5
        ? s : { width: r.width, height: r.height }));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [el, fixed.width, fixed.height, box]);
  return [setEl, { width: fixed.width ?? size.width, height: fixed.height ?? size.height }];
}
