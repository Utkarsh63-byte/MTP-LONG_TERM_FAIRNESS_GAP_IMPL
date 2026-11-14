import { describe, expect, test } from 'vitest';
import { CONTROL_ACTIONS, SHAPES, SPOTLIGHT_FALLBACK_S } from './contract';

// The keys docs/CONTRACTS.md section 7 added for spotlight and place search.
describe('contract key lists', () => {
  test('Session carries the spotlight and the suggested pickup', () => {
    expect(SHAPES.Session).toEqual(expect.arrayContaining(['spotlight', 'suggested_pickup']));
    expect(SHAPES.Session).toHaveLength(20);
  });

  test('Decision says when only the demo drivers competed', () => {
    expect(SHAPES.Decision).toContain('spotlight');
    expect(SHAPES.Decision).toHaveLength(12);
  });

  test('Search and SearchResult', () => {
    expect(SHAPES.Search).toEqual(['query', 'city', 'results', 'online']);
    expect(SHAPES.SearchResult).toEqual(['name', 'label', 'lat', 'lon', 'kind', 'source', 'node_id', 'zone', 'in_area']);
  });

  test('control actions and the spotlight window', () => {
    expect(CONTROL_ACTIONS).toEqual(['play', 'pause', 'speed', 'algorithm', 'traffic', 'surge', 'spotlight']);
    expect(SPOTLIGHT_FALLBACK_S).toBe(60);
  });
});
