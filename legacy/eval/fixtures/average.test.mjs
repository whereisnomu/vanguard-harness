import test from 'node:test';
import assert from 'node:assert/strict';
import { average } from './average.mjs';

test('calculates average for a non-empty list', () => {
  assert.equal(average([2, 3, 100]), 35);
});

test('returns zero for an empty list', () => {
  assert.equal(average([]), 0);
});
