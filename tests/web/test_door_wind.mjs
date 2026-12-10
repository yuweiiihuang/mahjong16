import assert from 'node:assert/strict';
import { test } from 'node:test';
import { doorWinds } from '../../ui/web/door-wind.mjs';

test('door winds start at the opener and follow seating order', () => {
  assert.deepEqual(doorWinds({seating_order:[0,2,1,3], opener:1}), ['W','E','N','S']);
});

test('door winds are unavailable without a valid opener or while waiting', () => {
  const base = {seating_order:[0,2,1,3]};
  for (const state of [base, {...base, opener:null}, {...base, opener:7},
    {...base, opener:1, waiting:true}, null]) assert.equal(doorWinds(state), null);
});
