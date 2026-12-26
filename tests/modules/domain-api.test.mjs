import test from 'node:test';
import assert from 'node:assert/strict';
import { createDomainApi, createEvents, executeNative } from '../../gravewright/modules/static/gravewright_modules/domain-api.js';
import { Lifetime } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';
import { BrowserBridge } from '../../gravewright/modules/static/gravewright_modules/browser-bridge.js';

// BrowserBridge subscriptions need only an EventTarget, not a renderer.
globalThis.window = new EventTarget();

test('explicit domain methods share one transport and preserve request options', async () => {
  const calls = [];
  const api = createDomainApi(async (...args) => { calls.push(args); return { id:'created' }; });
  const options = { requestId:'retry-id', signal:new AbortController().signal };
  await api.cards.draw({ deck_instance_id:'deck', count:1 }, options);
  await api.chat.send({ text:'Hello' }, options);
  await api.dice.roll('2d6+3', { visibility:'gm' }, options);
  await executeNative(api, 'items', 'folder-create', {name:'Equipment'}, options);
  assert.deepEqual(calls.map(c => c.slice(0,3)), [
    ['cards','draw',{deck_instance_id:'deck',count:1}],
    ['chat','send',{text:'Hello'}], ['dice','roll',{visibility:'gm',expression:'2d6+3'}],
    ['items','createFolder',{name:'Equipment'}],
  ]);
  assert.ok(calls.every(c => c[3] === options));
  assert.ok(Object.isFrozen(api.actors));
  assert.equal(api.actors.command, undefined);
  await assert.rejects(executeNative(api,'items','executeSql',{}), {code:'unavailable'});
});

test('actor convenience update and combat turns retain optimistic versions', async () => {
  const calls = [];
  const api = createDomainApi(async (domain, method, payload) => {
    calls.push([domain,method,payload]);
    if (domain === 'actors' && method === 'state') return {actors:[{id:'hero',version:7}]};
    if (domain === 'combat' && method === 'state') return {version:11};
    return {};
  });
  await api.actors.update('hero',{name:'Renamed'});
  await api.combat.nextTurn();
  assert.deepEqual(calls[1],['actors','update',{id:'hero',name:'Renamed',version:7}]);
  assert.deepEqual(calls[3],['combat','nextTurn',{version:11}]);
  await assert.rejects(api.actors.get('private'),{code:'not_found'});
});

test('clock collections and mutations preserve scope, revisions and retry identity', async () => {
  const calls = [], clock = { id: 'clock', sceneId: null, version: 3 };
  const api = createDomainApi(async (...args) => { calls.push(args); return { clocks: [clock] }; });
  const options = { requestId: 'logical-clock-operation' };
  const context = { sceneId: 'scene', mapId: 'scene' };
  assert.equal(await api.clocks.get('clock', context), clock);
  await assert.rejects(api.clocks.get('unavailable', context), { code: 'not_found' });
  const payload = { ...context, id: clock.id, version: clock.version, scopeSceneId: null, name: 'Campaign clock' };
  await api.clocks.update(payload, options);
  await api.clocks.advance({ ...context, id: clock.id, version: 4, delta: -1 }, options);
  assert.deepEqual(calls.at(-2), ['clocks', 'update', payload, options]);
  assert.deepEqual(calls.at(-1), ['clocks', 'advance', { ...context, id: 'clock', version: 4, delta: -1 }, options]);
  assert.equal(clock.version, 3);
});

test('mind maps expose graph reads, typed links and revisioned commands without implicit grants', async () => {
  const calls = [], row = { id: 'map', version: 4, canEdit: false };
  const api = createDomainApi(async (...args) => { calls.push(args); return { mindmaps: [row] }; });
  const options = { requestId: 'one-graph-change' };
  assert.deepEqual(await api.mindmaps.list(), [row]);
  await assert.rejects(api.mindmaps.get('hidden'), { code: 'not_found' });
  for (const [method, payload] of [
    ['read', { id: row.id }], ['resources', { kinds: ['scene-object'], limit: 20 }],
    ['resolve', { reference: { kind: 'clock', id: 'clock' } }],
    ['update', { id: row.id, version: row.version, name: 'A graph' }],
    ['node', { id: row.id, version: row.version, nodeId: 'topic', patch: { completed: true } }],
  ]) {
    await api.mindmaps[method](payload, options);
    assert.deepEqual(calls.at(-1), ['mindmaps', method, payload, options]);
  }
  assert.equal(row.version, 4);
  assert.equal(row.canEdit, false);
  assert.deepEqual(api.capabilities().reads.mindmaps, ['read', 'resources', 'resolve']);
});

test('journal resource reads preserve typed identities and cancellation without granting target access', async () => {
  const calls = [], options = { signal: new AbortController().signal };
  const api = createDomainApi(async (...args) => { calls.push(args); return { resource: null }; });
  const catalog = { kinds: ['journal-page', 'scene-tile'], query: 'A location', limit: 20 };
  await api.journals.resources(catalog, options);
  assert.deepEqual(calls.at(-1), ['journals', 'resources', catalog, options]);
  const reference = { kind: 'scene-tile', id: '123' };
  assert.deepEqual(await api.journals.resolve({ reference }, options), { resource: null });
  assert.deepEqual(calls.at(-1), ['journals', 'resolve', { reference }, options]);
  assert.deepEqual(api.capabilities().reads.journals, ['resources', 'resolve']);
  assert.deepEqual(reference, { kind: 'scene-tile', id: '123' });
});

test('mind-map invalidations obtain a fresh projection and dispose their reads', async () => {
  const target = new EventTarget(), life = new Lifetime(), values = [], reads = [];
  const state = { mindmaps: [{ id: 'shared', canEdit: false }] };
  createEvents(target, life, { tableId: 'campaign' }, async domain => { reads.push(domain); return state; })
    .on('mindmaps.changed', value => values.push(value));
  await new Promise(resolve => setImmediate(resolve));
  const emit = payload => target.dispatchEvent(new CustomEvent('gravewright:api-event', { detail: { type: 'api.changed', payload } }));
  emit({ tableId: 'foreign', domain: 'mindmaps' });
  emit({ tableId: 'campaign', domain: 'clues' });
  emit({ tableId: 'campaign', domain: 'mindmaps', state: { secret: 'UNTRUSTED_STATE' } });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(reads, ['mindmaps', 'mindmaps']);
  assert.deepEqual(values.at(-1), { module: 'mindmaps', state, tableId: 'campaign' });
  assert.equal(JSON.stringify(values).includes('UNTRUSTED_STATE'), false);
  await life.close(); emit({ tableId: 'campaign', domain: 'mindmaps' });
  assert.equal(reads.length, 2);
});

test('clock events filter other scenes and campaigns and release their listener', async () => {
  const target = new EventTarget(), life = new Lifetime(), values = [];
  const events = createEvents(target, life, { tableId: 'table', sceneId: 'scene' });
  events.on('clocks.changed', payload => values.push(payload));
  const emit = payload => target.dispatchEvent(new CustomEvent('gravewright:api-event', { detail: { type: 'resources.state', payload } }));
  emit({ tableId: 'other', sceneId: 'scene', module: 'clocks' });
  emit({ tableId: 'table', sceneId: 'other', module: 'clocks' });
  emit({ tableId: 'table', sceneId: 'scene', module: 'combat' });
  const projection = { tableId: 'table', sceneId: 'scene', module: 'clocks', state: { clocks: [] } };
  emit(projection);
  assert.deepEqual(values, [projection]);
  await life.close();
  emit(projection);
  assert.equal(values.length, 1);
});

test('clue discovery methods retain revision and retry identity without changing the projected collection', async () => {
  const clue = { id: 'discovered', version: 5, discovered: true }, calls = [];
  const api = createDomainApi(async (...args) => { calls.push(args); return { clues: [clue] }; });
  const context = { sceneId: 'scene' }, options = { requestId: 'logical-discovery' };
  assert.deepEqual(await api.clues.list(context), [clue]);
  await assert.rejects(api.clues.get('undiscovered', context), { code: 'not_found' });
  for (const action of ['reveal', 'hide', 'reset']) {
    const payload = { ...context, id: clue.id, version: clue.version };
    await api.clues[action](payload, options);
    assert.deepEqual(calls.at(-1), ['clues', action, payload, options]);
  }
  assert.equal(clue.version, 5);
});

test('clue subscriptions read authorized state and never forward an invalidation as a discovery', async () => {
  const target = new EventTarget(), life = new Lifetime(), values = [], reads = [];
  const projection = { clues: [{ id: 'discovered', content: 'Public finding' }] };
  const events = createEvents(target, life, { tableId: 'table', sceneId: 'scene' }, async domain => {
    reads.push(domain); return projection;
  });
  events.on('clues.changed', value => values.push(value));
  await new Promise(resolve => setImmediate(resolve));
  const emit = payload => target.dispatchEvent(new CustomEvent('gravewright:api-event', {
    detail: { type: 'api.changed', payload },
  }));
  emit({ tableId: 'foreign', domain: 'clues' });
  emit({ tableId: 'table', domain: 'clocks' });
  emit({ tableId: 'table', domain: 'clues', state: { clues: [{ gmNotes: 'NEVER FORWARD' }] } });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(reads, ['clues', 'clues']);
  assert.equal(values.length, 2);
  assert.deepEqual(values.at(-1), { module: 'clues', state: projection, tableId: 'table', sceneId: 'scene' });
  assert.equal(JSON.stringify(values).includes('NEVER FORWARD'), false);
  await life.close();
  emit({ tableId: 'table', domain: 'clues' });
  assert.equal(reads.length, 2);
});

test('event subscriptions filter table, scene and resource and release on disposal', async () => {
  const target = new EventTarget(), life = new Lifetime(), values = [];
  const events = createEvents(target, life, {tableId:'table',sceneId:'scene'});
  const off = events.on('combat.changed', payload => values.push(payload));
  const emit = payload => target.dispatchEvent(new CustomEvent('gravewright:api-event', {detail:{type:'resources.state',payload}}));
  emit({tableId:'other',sceneId:'scene',module:'combat'});
  emit({tableId:'table',sceneId:'other',module:'combat'});
  emit({tableId:'table',sceneId:'scene',module:'cards'});
  emit({tableId:'table',sceneId:'scene',module:'combat'});
  assert.equal(values.length,1);
  off(); off();
  emit({tableId:'table',sceneId:'scene',module:'combat'});
  assert.equal(values.length,1);
  events.on('combat.changed', payload => values.push(payload));
  await life.close();
  emit({tableId:'table',sceneId:'scene',module:'combat'});
  assert.equal(values.length,1);
  assert.throws(() => events.on('actors.changed',()=>{}),{code:'stale_context'});
});

test('module API retains its own identity during interleaved calls and cancels stale mounts', async () => {
  const bridge = new BrowserBridge('table'), calls = [], first = new Lifetime(), second = new Lifetime();
  bridge.ensure = async () => {};
  bridge.request = async (path,payload,signal) => { calls.push({path,payload,signal}); return {id:payload.mountId}; };
  const a = bridge.api({moduleId:'one',tableId:'table',mountId:'a',moduleSetRevision:'1',sceneId:'scene-a'}, first);
  const b = bridge.api({moduleId:'two',tableId:'table',mountId:'b',moduleSetRevision:'1',sceneId:'scene-b'}, second);
  await Promise.all([a.chat.send({text:'one'}),b.chat.send({text:'two'})]);
  assert.equal(calls[0].payload.mountId,'a');
  assert.equal(calls[1].payload.mountId,'b');
  assert.equal(calls[0].payload.sceneId,'scene-a');
  assert.match(calls[1].path,/modules\/two\/api$/);
  await first.close();
  await assert.rejects(a.items.state(),{code:'stale_context'});
  await b.items.state();
  const controller = new AbortController(); controller.abort();
  await assert.rejects(b.items.state({}, {signal:controller.signal}),{code:'cancelled'});
  await second.close();
});

test('death markers take one token or several and keep marker options apart from call options', async () => {
  const calls = [];
  const api = createDomainApi(async (...args) => { calls.push(args); return { markers: { foe: null }, changed: [] }; });
  const options = { requestId: 'logical-death' };
  assert.deepEqual(await api.tokens.deathMarker.get('foe'), { foe: null });
  await api.tokens.deathMarker.set(['foe', 'ally'], { label: 'Ruined', scale: .5 }, options);
  await api.tokens.deathMarker.set('foe');
  await api.tokens.deathMarker.clear('foe', options);
  assert.deepEqual(calls.map(call => call.slice(0, 3)), [
    ['tokens', 'deathMarkers', { tokenIds: ['foe'] }],
    ['tokens', 'setDeathMarker', { tokenIds: ['foe', 'ally'], options: { label: 'Ruined', scale: .5 } }],
    ['tokens', 'setDeathMarker', { tokenIds: ['foe'], options: {} }],
    ['tokens', 'clearDeathMarker', { tokenIds: ['foe'] }],
  ]);
  assert.equal(calls[1][3], options);
  assert.ok(Object.isFrozen(api.tokens.deathMarker));
  assert.ok(api.capabilities().reads.tokens.includes('deathMarkers'));
});

test('death marker events arrive once per token, within the scope, until disposal', () => {
  const target = new EventTarget(), life = new Lifetime(), seen = [];
  const events = createEvents(target, life, { tableId: 'table', sceneId: 'scene' }, () => assert.fail('no state read'));
  const stop = events.on('tokens.deathMarker.changed', event => seen.push(event));
  const send = (tableId = 'table') => target.dispatchEvent(new CustomEvent('gravewright:api-event', { detail: {
    type: 'tokens.deathMarker.changed', payload: { tableId, origin: { type: 'gm' }, changes: [
      { tokenId: 'a', sceneId: 'scene', state: { label: null } }, { tokenId: 'b', sceneId: 'scene', state: null },
      { tokenId: 'c', sceneId: 'other', state: null }] } } }));
  send(); send('elsewhere');
  assert.deepEqual(seen, [
    { tokenId: 'a', sceneId: 'scene', state: { label: null }, origin: { type: 'gm' }, tableId: 'table' },
    { tokenId: 'b', sceneId: 'scene', state: null, origin: { type: 'gm' }, tableId: 'table' }]);
  stop(); send();
  assert.equal(seen.length, 2);
});

// A page that holds one current token projection, and a module reading over HTTP.
function heldPage(identity = {tableId: 'table', sceneId: 'scene'}) {
  const target = new EventTarget(), life = new Lifetime(), values = [], reads = [], pending = [];
  const page = {held: undefined};
  target.gravewrightRealtime = {projection: (domain, sceneId) =>
    domain === 'tokens' && sceneId === 'scene' ? page.held && structuredClone(page.held) : undefined};
  createEvents(target, life, identity, domain => { reads.push(domain); return new Promise(resolve => pending.push(resolve)); })
    .on('tokens.changed', value => values.push(value));
  const settle = () => new Promise(resolve => setImmediate(resolve));
  return {life, page, values, reads, settle,
    async answer(tokens) { pending.shift()({mapId: 'scene', tokens}); await settle(); },
    changed(payload = {}) {
      target.dispatchEvent(new CustomEvent('gravewright:api-event',
        {detail: {type: 'api.changed', payload: {tableId: 'table', domain: 'tokens', ...payload}}}));
    }};
}

test('a change this page already received reaches modules without another read', async () => {
  const module = heldPage();
  await module.answer([{id: 'hero', gridX: 1}]);
  module.page.held = {state: {mapId: 'scene', tokens: [{id: 'hero', gridX: 2}]}, revision: 1};
  module.changed({sceneId: 'scene'});
  assert.equal(module.reads.length, 1);
  assert.deepEqual(module.values.at(-1), {mapId: 'scene', tokens: [{id: 'hero', gridX: 2}], tableId: 'table', sceneId: 'scene'});
  // Without a current projection, or for a scene the page does not show, the server answers.
  module.page.held = undefined;
  module.changed({sceneId: 'scene'});
  assert.equal(module.reads.length, 2);
  await module.answer([]);
  module.page.held = {state: {mapId: 'scene', tokens: []}, revision: 2};
  module.changed({sceneId: 'other'});
  assert.equal(module.reads.length, 3);
  await module.answer([]);
  module.changed();
  assert.equal(module.reads.length, 4);
});

test('a presentation or a module without a scene never receives the page projection', async () => {
  for (const identity of [{tableId: 'table', sceneId: 'scene', presentationTicket: 'ticket'}, {tableId: 'table'}]) {
    const module = heldPage(identity);
    await module.answer([]);
    module.page.held = {state: {mapId: 'scene', tokens: [{id: 'page-only'}]}, revision: 1};
    module.changed({sceneId: 'scene'});
    assert.equal(module.reads.length, 2);
    await module.answer([]);
    assert.equal(JSON.stringify(module.values).includes('page-only'), false);
  }
});

test('an older read that finishes last does not replace the change received meanwhile', async () => {
  const module = heldPage();
  module.page.held = {state: {mapId: 'scene', tokens: [{id: 'hero', gridX: 5}]}, revision: 1};
  module.changed({sceneId: 'scene'});
  await module.answer([{id: 'hero', gridX: 4}]);
  assert.equal(module.values.at(-1).tokens[0].gridX, 5);
  assert.equal(module.reads.length, 1);
});

test('a commit that changed nothing this member sees does not call modules again', async () => {
  const module = heldPage();
  await module.answer([{id: 'hero', gridX: 1}]);
  module.page.held = {state: {mapId: 'scene', tokens: [{id: 'hero', gridX: 1}]}, revision: 7};
  // The first notice replaces what was read over HTTP, which may be older or newer.
  module.changed({sceneId: 'scene', stateOnly: true});
  assert.equal(module.values.length, 2);
  module.changed({sceneId: 'scene', stateOnly: true});
  assert.equal(module.values.length, 2);
  // An actor edit leaves the tokens equal, but modules may read the sheet after it.
  module.changed({sceneId: 'scene'});
  assert.equal(module.values.length, 3);
  module.page.held = {state: {mapId: 'scene', tokens: []}, revision: 8};
  module.changed({sceneId: 'scene', stateOnly: true});
  assert.deepEqual(module.values.at(-1).tokens, []);
  assert.equal(module.reads.length, 1);
});
