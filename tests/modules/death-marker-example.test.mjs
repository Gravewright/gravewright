import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// The documented example ships as package source, outside any module scope.
const source = readFileSync(new URL('../../docs/examples/example.wound-death/main.js', import.meta.url), 'utf8');
const example = (await import('data:text/javascript,' + encodeURIComponent(source))).default;

function mount(role) {
  const calls = [];
  let changed, surface;
  const record = method => async (...args) => { calls.push([method, ...args]); };
  const api = { events: { on: (name, handler) => { assert.equal(name, 'tokens.changed'); changed = handler; } },
    tokens: { deathMarker: { set: record('set'), clear: record('clear') } } };
  example.register({ register: (name, callback) => { assert.equal(name, 'scene.controls'); surface = callback; } });
  surface({ api, context: { role } });
  return { calls, change: async tokens => { changed?.({ tokens }); await new Promise(resolve => setTimeout(resolve)); } };
}
const token = (id, wounds, deathMarker = null) => ({ id, deathMarker, conditions: Array(wounds).fill({ label: 'Wound' }) });

test('the example marks by its own rule and clears only the marker it placed', async () => {
  const { calls, change } = mount('gm');
  const own = { label: 'Died of wounds' };
  await change([token('a', 3), token('b', 2), token('c', 3, own), token('d', 0, { label: null })]);
  await change([token('a', 1, own), token('d', 0, { label: null })]);
  assert.deepEqual(calls, [['set', ['a'], own], ['clear', ['a']]]);
});

test('the example does nothing for a player', async () => {
  const { calls, change } = mount('player');
  await change([token('a', 3)]);
  assert.deepEqual(calls, []);
});
