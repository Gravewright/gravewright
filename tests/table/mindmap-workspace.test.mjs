import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';

const source = readFileSync(new URL('../../gravewright/table/static/gravewright_table/mindmap-workspace.js', import.meta.url), 'utf8')
  .replace(/^import .* from .*;$/gm, '');

// Mounts the workspace with a virtual clock and counts mind map reads.
function workspace() {
  const listeners = new Map(), timers = new Map();
  let now = 0, next = 0, reads = 0;
  const intervals = [], subscriptions = [], shown = [];
  const node = () => ({dataset: {}, hidden: false, addEventListener() {}, setAttribute() {}, append() {}});
  const toggle = node();
  const root = {...node(), dataset: {tableId: 'table-1', management: 'false'}, querySelector: () => toggle};
  const window = {
    addEventListener(type, handler) { listeners.set(type, [...(listeners.get(type) || []), handler]); },
    gravewrightRealtime: {subscribeModule: (...args) => subscriptions.push(args)},
  };
  const context = {
    window, crypto: {randomUUID: () => 'id'},
    document: {querySelector: selector => selector === '#table-workspace' ? root : null, createElement: node},
    AbortController, Promise, Set, Array,
    setTimeout: (fn, ms) => { timers.set(++next, {fn, at: now + ms}); return next; },
    clearTimeout: handle => timers.delete(handle),
    setInterval: (fn, ms) => intervals.push({fn, ms}), clearInterval: () => { intervals.length = 0; },
    gravewright: {forTable: () => ({mindmaps: {state: async () => { reads++; return {mindmaps: [], canManage: true}; }}})},
    createTranslator: () => ({t: key => key, onChange: () => () => {}}),
    afterContentReady() {}, mountModal() {},
    mountMindmaps: () => ({update: value => shown.push(value), open() {}, destroy() {}}),
  };
  runInNewContext(source, context);
  return {
    frame(type) { for (const handler of listeners.get('gravewright:api-event') || []) handler({detail: {type, payload: {}}}); },
    async advance(ms) {
      now += ms;
      for (const [handle, timer] of [...timers]) if (timer.at <= now) { timers.delete(handle); timer.fn(); }
      await new Promise(resolve => setImmediate(resolve));
    },
    emit(type, detail) { for (const handler of listeners.get(type) || []) handler({detail}); },
    intervals, subscriptions, shown,
    get reads() { return reads; },
  };
}

test('pointer, drag, camera and liveness frames do not reload mind maps', async () => {
  const table = workspace();
  for (const type of ['maps.cursor', 'token.drag', 'scene.viewport.ready',
    'session.ping', 'table.presence', 'maps.ping']) {
    table.frame(type);
    await table.advance(200);
  }
  assert.equal(table.reads, 0);
});

test('table state never reloads mind maps: the server sends the projections that changed', async () => {
  const table = workspace();
  for (const type of ['tokens.state', 'maps.layers', 'actors.state', 'journals.state', 'resources.state', 'api.changed'])
    table.frame(type);
  table.emit('gravewright:tokens', {});
  table.emit('gravewright:resources', {module: 'audio', state: {}});
  await table.advance(200);
  assert.equal(table.reads, 0);
  table.emit('gravewright:resources', {module: 'mindmaps', state: {mindmaps: [{id: 'plan'}], canManage: true}});
  assert.equal(table.shown.at(-1).mindmaps[0].id, 'plan');
  assert.equal(table.reads, 0);
});

test('scene access and deleted messages still reload mind maps once per burst', async () => {
  const table = workspace();
  table.emit('gravewright:maps', {});
  table.frame('chat.moderated');
  await table.advance(200);
  assert.equal(table.reads, 1);
});

test('a reconnection subscribes again and one check per minute reads the mind maps', async () => {
  const table = workspace();
  table.emit('gravewright:connected');
  assert.deepEqual(table.subscriptions.map(row => [...row]), [['mindmaps', null]]);
  assert.deepEqual(table.intervals.map(row => row.ms), [60000]);
  table.intervals[0].fn();
  await table.advance(0);
  assert.equal(table.reads, 1);
});
