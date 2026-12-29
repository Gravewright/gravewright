import test from 'node:test';
import assert from 'node:assert/strict';
import { ModuleRuntime } from '../../gravewright/modules/static/gravewright_modules/module-runtime.js';

const ORIGIN = 'http://table.test';
const row = (id, version = '1.0.0', extra = {}) => ({ id, version, baseUrl: `/api/module-packages/${id}/${version}/digest/`, entry: 'main.js', ...extra });
const state = (revision, ...modules) => ({ moduleSetRevision: revision, modules });
/** A runtime whose packages are the given `setup` functions, by id. */
function fixture(entries, options = {}) {
  const log = [], reports = [], imported = [];
  const runtime = new ModuleRuntime({
    origin: ORIGIN, report: (error, id) => reports.push([id, error.message]),
    create: (descriptor, life) => ({ id: descriptor.id, life, log }),
    importer: async url => {
      imported.push(url);
      const id = url.split('/')[5], entry = entries[id];
      if (entry instanceof Error) throw entry;
      return { default: typeof entry === 'function' ? { setup: entry } : entry };
    }, ...options });
  return { runtime, log, reports, imported, states: () => Object.fromEntries([...runtime.status].map(([id, status]) => [id, status.state])) };
}
const speaks = api => { api.log.push(`${api.id} start`); api.life.onDispose(() => { api.log.push(`${api.id} stop`); }); };

test('modules start in the order of the table and stop in reverse', async () => {
  const { runtime, log, states } = fixture({ a: speaks, b: speaks });
  await runtime.reconcile(state('1', row('a'), row('b')));
  assert.deepEqual(states(), { a: 'running', b: 'running' });
  await runtime.reconcile(state('2'));
  assert.deepEqual(log, ['a start', 'b start', 'b stop', 'a stop']);
  assert.deepEqual(states(), {});
});

test('a change of the set restarts only what changed', async () => {
  const { runtime, log, imported } = fixture({ a: speaks, b: speaks, c: speaks });
  await runtime.reconcile(state('1', row('a'), row('b')));
  await runtime.reconcile(state('2', row('a'), row('b', '1.1.0'), row('c')));
  assert.deepEqual(log, ['a start', 'b start', 'b stop', 'b start', 'c start']);
  assert.equal(runtime.revision, '2');
  assert.equal(imported.filter(url => url.includes('/a/')).length, 1);
});

test('a module that fails in setup ends what it left behind and stops nobody else', async () => {
  const { runtime, log, reports, states } = fixture({ a: speaks, bad: api => { speaks(api); throw Error('broken'); }, missing: Error('404'), b: speaks });
  await runtime.reconcile(state('1', row('a'), row('bad'), row('missing'), row('b')));
  assert.deepEqual(log, ['a start', 'bad start', 'bad stop', 'b start']);
  assert.deepEqual(states(), { a: 'running', bad: 'failed', missing: 'failed', b: 'running' });
  assert.deepEqual(reports, [['bad', 'broken'], ['missing', '404']]);
  assert.equal(runtime.status.get('bad').message, 'broken');
  await runtime.reconcile(state('2', row('a'), row('b')));
  assert.deepEqual(states(), { a: 'running', b: 'running' });
});

test('packages of the previous API, without setup or without browser code are told apart', async () => {
  const { runtime, states, reports, imported } = fixture({ old: { start() {}, stop() {} }, empty: {} });
  await runtime.reconcile(state('1', row('old'), row('empty'), row('data', '1.0.0', { entry: undefined }), row('newer', '1.0.0', { incompatible: '>=9.0.0' })));
  assert.deepEqual(states(), { old: 'previous', empty: 'failed', newer: 'incompatible' });
  assert.equal(runtime.status.get('newer').requires, '>=9.0.0');
  assert.deepEqual(reports.map(([id]) => id), ['old', 'empty']);
  assert.equal(imported.length, 2);
});

test('a setup that never ends is given up, and the others still start', async () => {
  const { runtime, states, log } = fixture({ slow: api => { speaks(api); return new Promise(() => {}); }, b: speaks }, { setupMs: 20 });
  await runtime.reconcile(state('1', row('slow'), row('b')));
  assert.deepEqual(states(), { slow: 'failed', b: 'running' });
  assert.deepEqual(log, ['slow start', 'slow stop', 'b start']);
});

test('entries outside the package address are never imported', async () => {
  const { runtime, imported, states } = fixture({});
  await runtime.reconcile(state('1', row('a', '1.0.0', { entry: '../../other/main.js' }), row('b', '1.0.0', { entry: 'https://elsewhere.test/main.js' }),
    row('c', '1.0.0', { baseUrl: 'https://elsewhere.test/api/module-packages/c/' }), row('d', '1.0.0', { entry: 'main.js?x' })));
  assert.deepEqual(imported, []);
  assert.deepEqual(new Set(Object.values(states())), new Set(['failed']));
});

test('closing the page ends every module, also one still starting', async () => {
  let release;
  const { runtime, log } = fixture({ a: speaks, b: api => { speaks(api); return new Promise(resolve => { release = resolve; }); }, c: speaks });
  const started = runtime.reconcile(state('1', row('a'), row('b'), row('c')));
  while (!release) await new Promise(resolve => setTimeout(resolve));
  runtime.close(); release();
  await started;
  assert.deepEqual(log.toSorted(), ['a start', 'a stop', 'b start', 'b stop']);
  assert.equal(runtime.active.size, 0);
});
