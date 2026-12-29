import test from 'node:test';
import assert from 'node:assert/strict';
import { drawGuarded } from './render-guard.js';

const layer = name => ({ name, attached: true, attach() { this.attached = true; }, detach() { this.attached = false; } });
const guard = (layers, breaks) => {
  const failed = [], calls = { draws: 0, recovers: 0 };
  drawGuarded(() => { calls.draws++; if (breaks(layers)) throw Error('draw'); }, layers, () => { calls.recovers++; }, (row, error) => failed.push([row.name, error.message]));
  return { failed, ...calls, attached: layers.filter(row => row.attached).map(row => row.name) };
};

test('a good frame is drawn once', () => {
  assert.deepEqual(guard([layer('a')], () => false), { failed: [], draws: 1, recovers: 0, attached: ['a'] });
});

test('only the faulty layer stays out', () => {
  const result = guard([layer('a'), layer('bad'), layer('c')], rows => rows[1].attached);
  assert.deepEqual(result.failed, [['bad', 'draw']]);
  assert.deepEqual(result.attached, ['a', 'c']);
});

test('a failure of the board itself blames no layer', () => {
  const layers = [layer('a')];
  assert.throws(() => guard(layers, () => true), /draw/);
  assert.equal(layers[0].attached, true);
  assert.throws(() => guard([], () => true), /draw/);
});
