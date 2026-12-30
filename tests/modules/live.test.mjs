import test from 'node:test';
import assert from 'node:assert/strict';
import { LiveStore, createLive } from '../../gravewright/modules/static/gravewright_modules/live.js';
import { Lifetime, ModuleError } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';

const entry = (id, value, extra = {}) => ({ id, module: 'm', name: 'n', list: false, value, revision: 1, expiresAt: null, ...extra });
function clock() {
  let now = 1000, pending = [];
  return { now: () => now, schedule: (work, delay) => { const row = { work, at: now + delay }; pending.push(row); return row; },
    cancel: row => { pending = pending.filter(other => other !== row); },
    advance(ms) { now += ms; for (const row of pending.filter(other => other.at <= now)) { pending = pending.filter(other => other !== row); row.work(); } } };
}
/** A store and a server that keeps the entries and answers as the real one. */
function fixture() {
  const time = clock(), store = new LiveStore({ ...time, report: error => { throw error; } }), life = new Lifetime(), sent = [], rows = new Map();
  let next = 0;
  const publish = () => store.receive({ entries: [...rows.values()] });
  const send = async command => {
    sent.push(command);
    const { action, name, list } = command, mine = [...rows.values()].filter(row => row.name === name && row.list === list);
    if (action === 'read') return mine;
    if (action === 'clear') { for (const row of mine) rows.delete(row.id); publish(); return null; }
    if (action === 'remove') { rows.delete(command.id); publish(); return null; }
    const row = action === 'set' ? mine[0] : rows.get(command.id);
    if (action !== 'add' && command.expectedRevision !== (row?.revision ?? null)) throw new ModuleError('conflict');
    const saved = entry(row?.id ?? `id${++next}`, command.value, { name, list, revision: (row?.revision ?? 0) + 1 });
    rows.set(saved.id, saved); publish();
    return saved;
  };
  publish();
  return { time, store, life, sent, rows, publish, live: createLive({ store, send, module: 'm', life }) };
}

test('a value tells its readers each change once, starting with the current one', async () => {
  const { live, store, life } = fixture(), seen = [], value = live.value('n', { audience: 'everyone' });
  value.onChange(next => seen.push(next));
  await value.set({ step: 1 });
  store.receive({ entries: [...store.entries.values()] });
  await value.update(now => ({ step: now.step + 1 }));
  await value.clear();
  assert.deepEqual(seen, [null, { step: 1 }, { step: 2 }, null]);
  await life.close();
  assert.throws(() => value.get(), { code: 'stale_context' });
});

test('what a module reads is its own copy', async () => {
  const { live } = fixture(), value = live.value('n');
  await value.set({ deep: { a: 1 } });
  value.get().deep.a = 2;
  assert.deepEqual(value.get(), { deep: { a: 1 } });
});

test('set answers a conflict; update reads again and applies its change over it', async () => {
  const { live, rows, publish, sent } = fixture(), value = live.value('n');
  await value.set({ count: 1 });
  const [row] = rows.values();
  rows.set(row.id, { ...row, revision: 5, value: { count: 10 } });
  await assert.rejects(value.set({ count: 2 }), { code: 'conflict' });
  assert.deepEqual(await value.update(now => ({ count: now.count + 1 })), { count: 11 });
  assert.equal(sent.filter(({ action }) => action === 'read').length, 1);
  publish();
  assert.deepEqual(value.get(), { count: 11 });
});

test('writes of one name leave in the order they were asked for', async () => {
  const { live } = fixture(), value = live.value('n');
  await Promise.all([value.set(1), value.update(now => now + 1), value.update(now => now * 10)]);
  assert.equal(value.get(), 20);
});

test('the defaults of a value go with its first write, and later writes keep what it has', async () => {
  const { live, sent } = fixture(), value = live.value('n', { audience: 'everyone', expires: 8000 });
  await value.set(1); await value.set(2); await value.set(3, { audience: 'gm' });
  assert.deepEqual(sent.map(({ audience, expires }) => [audience, expires]), [['everyone', 8000], [undefined, undefined], ['gm', undefined]]);
});

test('a list tells what was added, changed and removed', async () => {
  const { live } = fixture(), list = live.list('n'), seen = [];
  list.onChange(({ items, added, changed, removed }) => seen.push([items.length, added.map(row => row.name), changed.map(row => row.name), removed.map(row => row.name)]));
  const id = await list.add({ name: 'Bard' });
  await list.update(id, row => ({ ...row, name: 'Skald' }));
  await list.remove(id);
  assert.deepEqual(seen, [[0, [], [], []], [1, ['Bard'], [], []], [1, [], ['Skald'], []], [0, [], [], ['Skald']]]);
  await assert.rejects(list.update(id, row => row), { code: 'not_found' });
});

test('entries end by the clock of the server, without another message', () => {
  const { live, store, time } = fixture(), seen = [];
  live.value('n').onChange(next => seen.push(next));
  store.receive({ entries: [entry('a', 'brief', { expiresAt: 1500 })] });
  time.advance(499); assert.deepEqual(seen, [null, 'brief']);
  time.advance(1); assert.deepEqual(seen, [null, 'brief', null]);
});

test('a value that the server ended first makes room for the next one, with the defaults of a new value', async () => {
  const { live, store, rows, sent } = fixture(), value = live.value('n', { audience: 'everyone', expires: 8000 });
  const still = expiresAt => store.receive({ entries: [entry('a', 'brief', { expiresAt })] });
  still(1050);
  assert.equal(await value.set('next'), 'next');
  assert.deepEqual(sent.map(({ action, audience, expires, expectedRevision }) => [action, audience, expires, expectedRevision]),
    [['set', undefined, undefined, 1], ['read', undefined, undefined, undefined], ['set', 'everyone', 8000, null]]);
  // Somebody wrote another value after it ended: that one is not replaced unseen.
  rows.set('b', entry('b', 'theirs', { revision: 4 })); rows.delete('id1'); still(1050);
  await assert.rejects(value.set('mine'), { code: 'conflict' });
  // A value that had long to go was removed by somebody.
  rows.clear(); still(60_000);
  await assert.rejects(value.set('mine'), { code: 'conflict' });
});

test('nothing is told before the first state arrives, and modules do not see each other', () => {
  const store = new LiveStore(clock()), seen = [], live = createLive({ store, send() {}, module: 'm', life: new Lifetime() });
  live.value('n').onChange(next => seen.push(next));
  assert.deepEqual(seen, []);
  store.receive({ entries: [entry('a', 'theirs', { module: 'other' })] });
  assert.deepEqual(seen, [null]);
});

test('names, options and pictures are checked before leaving the page', () => {
  const { live } = fixture();
  for (const name of ['', ' a', 'a/b', 7]) assert.throws(() => live.value(name), { code: 'invalid_data' });
  assert.throws(() => live.value('n', { public: true }), { code: 'invalid_data' });
  assert.deepEqual(live.image({ actor: 'a' }), { $image: { actor: 'a' } });
  assert.throws(() => live.image({ actor: 'a', token: 't' }), { code: 'invalid_data' });
});
