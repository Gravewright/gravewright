import test from 'node:test';
import assert from 'node:assert/strict';
import { createPresentations, PresentationClock, presentationPosition } from '../../gravewright/modules/static/gravewright_modules/synchronized-presentations.js';
import { createPresentationSound, presentationAudio, onPresentationAudio } from '../../gravewright/modules/static/gravewright_modules/presentation-audio.js';
import { LiveStore } from '../../gravewright/modules/static/gravewright_modules/live.js';
import { Lifetime, ModuleError } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';
import { MapRenderer, projectPresentationLayer } from '../../gravewright/modules/static/gravewright_modules/renderer.js';

const flush = async () => { for (let count = 0; count < 30; count++) await Promise.resolve(); };
function timer() {
  let now = 1000, tasks = new Set();
  return { now: () => now,
    schedule(work, delay) { const task = { work, at: now + delay }; tasks.add(task); return task; },
    cancel(task) { tasks.delete(task); },
    advance(ms) {
      const end = now + ms;
      while (true) { const task = [...tasks].filter(task => task.at <= end).sort((a, b) => a.at - b.at)[0]; if (!task) break; tasks.delete(task); now = task.at; task.work(); }
      now = end;
    }, count: () => tasks.size,
  };
}
const definition = { sceneId: 'scene', levelId: null, duration: 5000, objects: [{ id: 'beam', kind: 'rect', options: { width: 40, height: 10, fill: '#00FF00' }, keyframes: [{ at: 0, x: 0 }, { at: 5000, x: 300 }] }] };
function fixture({ lateJoin = 'seek', onUnready = 'start', initial, waitMedia, realRenderer = false, transport = (_data, result) => result } = {}) {
  const time = timer(), life = new Lifetime(), store = new LiveStore({ ...time, report: assert.fail });
  const clock = new PresentationClock({ now: time.now }), sent = [], layers = [], samples = [], soundStates = [], errors = [];
  const rows = new Map(), receipts = new Map(), context = { id: 'scene', levelId: null };
  const emit = () => store.receive({ entries: [], presentations: [...rows.values()] });
  if (initial) rows.set(initial.id, initial);
  emit();
  const send = async data => {
    sent.push(data);
    if (data.action === 'clock') return { receivedAt: time.now() + 500, sentAt: time.now() + 500 };
    if (data.action === 'list') return structuredClone([...rows.values()]);
    if (data.action === 'play') {
      const row = { id: realRenderer ? '01234567-89ab-4cde-8fed-0123456789ab' : 'one', module: 'm', definition: structuredClone(data.definition), revision: 1,
        state: 'playing', position: 0, startsAt: time.now() + 1500, prepareUntil: time.now() + 1500,
        lateJoin, onUnready, prepared: false, canAcknowledge: true };
      rows.set(row.id, row); emit(); return structuredClone(row);
    }
    const row = rows.get(data.id);
    if (data.action === 'ready') { row.prepared = data.ready; emit(); return structuredClone(row); }
    if (receipts.has(data.requestId)) return structuredClone(receipts.get(data.requestId));
    if (data.expectedRevision !== row.revision) throw new ModuleError('conflict');
    row.position = presentationPosition(row, time.now() + 500);
    row.startsAt = time.now() + 500 + (data.action === 'resume' ? 250 : 0);
    row.state = { pause: 'paused', resume: 'playing', cancel: 'cancelled' }[data.action]; row.revision++;
    emit(); receipts.set(data.requestId, structuredClone(row)); return structuredClone(row);
  };
  const renderer = {
    addLayer(options) {
      const layer = { options, removed: false, objects: [], update(value) { Object.assign(this.options, value); }, remove() { this.removed = true; } };
      const draw = options => { const obj = { values: { ...options }, update(value) { Object.assign(this.values, value); }, setMask() {}, setFilters() {} }; layer.objects.push(obj); return obj; };
      Object.assign(layer, { draw, addText: draw, addSprite: draw, addVideo: options => ({ ...draw(options), ready: waitMedia ?? Promise.resolve(), duration: 5000, position: 0, play() {}, pause() {}, seek() {} }) });
      layers.push(layer); return layer;
    },
    load() { return { ready: waitMedia ?? Promise.resolve(), release() {} }; },
    timeline({ tracks }) { return { duration: tracks[0].keyframes.at(-1).at, seek(position) { samples.push(position); }, cancel() {} }; },
  };
  const sound = (id, item) => {
    const state = { id, item, removed: false }; soundStates.push(state);
    return { ready: Promise.resolve(), status: {}, update(value) { Object.assign(state, value); }, remove() { state.removed = true; } };
  };
  const nativeRenderer = realRenderer ? new MapRenderer({ map: { followers: new Set() } }) : null;
  const api = createPresentations({ store, send: async data => transport(data, await send(data)), renderer: nativeRenderer?.forModule('m', life, error => errors.push(error)) ?? renderer, module: 'm', life, scene: () => context, report: error => errors.push(error), clock, sound,
    ...(realRenderer ? {} : { project: (layer, mask) => { layer.coverage = structuredClone(mask); } }), ...time });
  return { ...time, life, store, api, clock, sent, rows, context, layers, samples, soundStates, errors, emit, nativeRenderer };
}

test('spatial mask refresh keeps one timeline and sound; revocation disposes old resources before reopening', async () => {
  const mask = { bounds: { x: 10, y: 20, width: 40, height: 40 }, columns: 2, rows: 2, bits: '8A==' };
  const initial = { id: 'spatial', module: 'm', revision: 1, state: 'playing', startsAt: 2500, position: 0,
    prepareUntil: 2500, lateJoin: 'seek', onUnready: 'start', prepared: true, canAcknowledge: false,
    definition: { ...definition, sounds: [{ src: '/game/audio/one', gain: .2, channel: 'sfx' }] },
    projection: { key: 'one', visible: true, mask } };
  const f = fixture({ initial }); await flush(); f.advance(1200); await flush();
  assert.equal(f.layers.length, 1); assert.equal(f.soundStates.length, 1);
  f.rows.set(initial.id, { ...initial, projection: { key: 'two', visible: true, mask: { ...mask, bits: 'wA==' } } });
  f.emit(); await flush();
  assert.equal(f.layers.length, 1, 'coverage changes do not duplicate graphics');
  assert.equal(f.layers[0].coverage.bits, 'wA==');
  assert.equal(f.soundStates.length, 1, 'coverage changes do not duplicate sound');
  f.rows.set(initial.id, { ...initial, definition: { ...initial.definition, objects: [], sounds: [] }, projection: { key: 'closed', visible: false, mask: null } });
  f.emit(); await flush();
  assert.equal(f.layers[0].removed, true); assert.equal(f.soundStates[0].removed, true);
  f.rows.set(initial.id, initial); f.emit(); await flush();
  assert.equal(f.soundStates.filter(sound => !sound.removed).length, 1);
  assert.deepEqual(f.layers.at(-1).coverage, mask);
  const previous = f.layers.at(-1);
  f.context.levelId = 'upper';
  f.rows.set(initial.id, { ...initial, definition: { ...initial.definition, levelId: 'upper' }, projection: { key: 'upper', visible: true, mask } });
  f.emit(); await flush();
  assert.equal(previous.removed, true, 'changing floors rebuilds a layer bound to the previous board context');
  assert.equal(f.soundStates.filter(sound => !sound.removed).length, 1);
  await f.life.close();
  assert.ok(f.layers.every(layer => layer.removed)); assert.ok(f.soundStates.every(sound => sound.removed));
});

test('authoritative coverage is world-space, bounded and persists until a renderer is attached', async () => {
  const f = fixture({ realRenderer: true });
  const handle = await f.api.play(definition); await flush();
  const layer = [...f.nativeRenderer.layers][0];
  projectPresentationLayer(layer.handle, { bounds: { x: 10, y: 20, width: 40, height: 40 }, columns: 2, rows: 2, bits: 'kA==' });
  assert.deepEqual(layer.projection, [{ x: 10, y: 20, width: 20, height: 20 }, { x: 30, y: 40, width: 20, height: 20 }]);
  assert.throws(() => projectPresentationLayer(layer.handle, { bounds: {}, columns: 1, rows: 1, bits: '/w==' }), error => error.code === 'invalid_data');
  projectPresentationLayer(layer.handle, null);
  assert.deepEqual(layer.projection, [], 'revocation is an empty mask, never an unmasked layer');
  await handle.cancel(); await f.life.close();
});

test('clock negotiation accounts for server processing and selects the lowest uncertainty sample', async () => {
  let local = 1000;
  const clock = new PresentationClock({ now: () => local });
  const delays = [[30, 10, 30], [5, 20, 5], [60, 5, 60]];
  const value = await clock.negotiate(async () => {
    const [out, processing, back] = delays.shift();
    const receivedAt = local + out + 700, sentAt = receivedAt + processing;
    local += out + processing + back;
    return { receivedAt, sentAt };
  });
  assert.deepEqual({ offset: value.offset, uncertainty: value.uncertainty, roundTrip: value.roundTrip }, { offset: 700, uncertainty: 5, roundTrip: 10 });
  assert.equal(clock.now(), local + 700);
});

test('an unused module creates no polling, timers or audio objects', async () => {
  const f = fixture(); await flush();
  assert.equal(f.sent.length, 0); assert.equal(f.count(), 0); assert.equal(f.layers.length, 0);
  await f.life.close();
});

test('scheduled graphics and audio share one clock across pause and resume', async () => {
  const f = fixture();
  const handle = await f.api.play({ ...definition, sounds: [{ trackId: 'track', src: '/game/audio/track', channel: 'sfx', gain: .3, at: 100 }] });
  await flush();
  assert.equal(f.layers[0].options.visible, false);
  assert.equal(f.sent.filter(row => row.action === 'ready').length, 1);
  f.advance(1200); await flush();
  assert.equal(f.layers[0].options.visible, true);
  assert.equal(f.samples.at(-1), 200);
  assert.equal(f.soundStates[0].offset, .1);
  assert.equal(f.soundStates[0].playing, true);
  await handle.pause(); f.advance(300); await flush();
  assert.equal(f.samples.at(-1), 200); assert.equal(f.soundStates[0].playing, false);
  await handle.resume(); f.advance(450); await flush();
  assert.equal(f.samples.at(-1), 400); assert.equal(f.soundStates[0].offset, .3);
  await handle.cancel();
  assert.equal(await handle.finished, 'cancelled'); assert.equal(f.layers[0].removed, true); assert.equal(f.soundStates[0].removed, true);
  assert.deepEqual(f.errors, []);
  await f.life.close(); assert.equal(f.count(), 0);
});

test('the same retry returns one controller and revision conflicts are explicit', async () => {
  const f = fixture(), handle = await f.api.play(definition); await flush();
  const bad = handle.pause({ expectedRevision: 99 });
  await assert.rejects(bad, { code: 'conflict' });
  assert.equal(handle.revision, 1);
  await handle.pause({ expectedRevision: 1, requestId: 'pause-identity' });
  assert.equal(f.sent.at(-1).requestId, 'pause-identity'); assert.equal(handle.revision, 2);
  await f.life.close();
});

test('late join seeks, restarts or skips according to the persisted policy', async () => {
  for (const lateJoin of ['seek', 'restart', 'skip']) {
    const initial = { id: 'old', module: 'm', definition, revision: 1, state: 'playing', position: 0,
      startsAt: 500, prepareUntil: 500, lateJoin, onUnready: 'start', prepared: true, canAcknowledge: false };
    const f = fixture({ initial }); await flush(); f.advance(25); await flush();
    assert.equal(f.sent.some(row => row.action === 'ready'), false);
    if (lateJoin === 'skip') assert.equal(f.layers.length, 0);
    else assert.equal(f.samples.at(-1), lateJoin === 'seek' ? 1025 : 25);
    await f.life.close();
  }
});

test('changing floors or losing audience disposes every local contribution', async () => {
  const f = fixture(); await f.api.play(definition); await flush();
  f.context.levelId = 'upper'; f.advance(25);
  assert.equal(f.layers[0].removed, true);
  f.context.levelId = null; f.emit(); await flush();
  assert.equal(f.layers.length, 2);
  f.rows.clear(); f.emit();
  assert.equal(f.layers[1].removed, true);
  await f.life.close();
});

test('a participant does not start a cancel-policy effect after an unready deadline', async () => {
  let release;
  const f = fixture({ onUnready: 'cancel', waitMedia: new Promise(resolve => { release = resolve; }) });
  await f.api.play({ ...definition, objects: [{ id: 'movie', kind: 'video', options: { width: 20, height: 20 }, source: { path: 'clip.webm', url: '/module/clip.webm' } }] });
  await flush(); f.advance(1200); release(); await flush();
  assert.equal(f.sent.some(row => row.action === 'ready'), false);
  assert.equal(f.layers[0].removed, true);
  await f.life.close();
});

test('native mixer registry exposes readiness and blocked audio without independent playback', async () => {
  let notifications = 0;
  const stop = onPresentationAudio(() => notifications++);
  const sound = createPresentationSound('synthetic-test', { src: '/game/audio/test', channel: 'sfx', gain: .2 });
  const [row] = presentationAudio();
  assert.equal(row.playing, false); assert.equal(sound.status.ready, false);
  row.loaded(); await sound.ready; assert.equal(sound.status.ready, true);
  row.blocked(); assert.equal(sound.status.blocked, true);
  row.started(); assert.equal(sound.status.blocked, false);
  sound.update({ offset: 1.2, playing: true }); assert.equal(row.offset, 1.2);
  sound.remove(); assert.equal(presentationAudio().length, 0);
  assert.equal(notifications, 3); stop();
});

test('hidden documents stop presentation audio and visuals, then seek the current shared time', async () => {
  const previous = globalThis.document, document = new EventTarget();
  document.hidden = false; globalThis.document = document;
  const f = fixture();
  try {
    await f.api.play({ ...definition, sounds: [{ trackId: 'track', src: '/game/audio/track', channel: 'sfx', gain: .3 }] });
    await flush(); f.advance(1300);
    assert.equal(f.soundStates[0].playing, true);
    document.hidden = true; document.dispatchEvent(new Event('visibilitychange'));
    assert.equal(f.soundStates[0].playing, false); assert.equal(f.layers[0].options.visible, false);
    const position = f.samples.at(-1); f.advance(1000); assert.equal(f.samples.at(-1), position);
    document.hidden = false; document.dispatchEvent(new Event('visibilitychange'));
    assert.equal(f.samples.at(-1), 1300); assert.equal(f.soundStates[0].playing, true);
  } finally { await f.life.close(); globalThis.document = previous; }
});

test('long-running effects recalibrate clock without creating idle module traffic', async () => {
  const f = fixture();
  await f.api.play({ ...definition, duration: 60000 }); await flush();
  assert.equal(f.sent.filter(row => row.action === 'clock').length, 3);
  f.advance(31050); await flush();
  assert.equal(f.sent.filter(row => row.action === 'clock').length, 6);
  await f.life.close();
});

test('real renderer facade accepts UUID presentation layers, timelines, masks and filters', async () => {
  const f = fixture({ realRenderer: true });
  const input = structuredClone(definition);
  Object.assign(input.objects[0], { mask: { shape: 'circle', radius: 10 }, filters: [{ type: 'brightness', value: 1.2 }] });
  await f.api.play(input); await flush(); f.advance(1250);
  assert.deepEqual(f.errors, []);
  assert.equal(f.nativeRenderer.layers.size, 1);
  const layer = [...f.nativeRenderer.layers][0], object = [...layer.objects][0];
  assert.equal(layer.id, 'p-01234567-89ab-4cde-8fed-0123456789ab');
  assert.equal(object.values.x, 15);
  assert.equal(object.mask.shape, 'circle'); assert.equal(object.filters[0].type, 'brightness');
  await f.life.close(); assert.equal(f.nativeRenderer.layers.size, 0); f.nativeRenderer.close();
});

test('parallel presentation objects share one native timeline instead of consuming one per object', async () => {
  const f = fixture({ realRenderer: true });
  const input = { ...definition, objects: Array.from({ length: 12 }, (_, index) => ({ ...structuredClone(definition.objects[0]), id: `beam${index}` })) };
  await f.api.play(input); await flush(); f.advance(1250);
  assert.deepEqual(f.errors, []);
  assert.equal(f.nativeRenderer.timelines.size, 1);
  const objects = [...[...f.nativeRenderer.layers][0].objects];
  assert.equal(objects.length, 12); assert.equal(objects.every(object => object.values.x === 15), true);
  await f.life.close(); f.nativeRenderer.close();
});

test('a recipient that negotiated clock before publication still starts the playback loop', async () => {
  const f = fixture(); await f.api.clock();
  f.rows.set('incoming', { id: 'incoming', module: 'm', definition, revision: 1, state: 'playing', position: 0,
    startsAt: 1500, prepareUntil: 1500, lateJoin: 'seek', onUnready: 'start', prepared: true, canAcknowledge: false });
  f.emit(); await flush(); f.advance(200);
  assert.equal(f.samples.at(-1), 200); assert.deepEqual(f.errors, []);
  await f.life.close();
});

test('a delayed control receipt cannot overwrite a newer shared revision', async () => {
  let release;
  const f = fixture({ transport: (data, result) => data.action === 'pause' ? new Promise(resolve => { release = () => resolve(result); }) : result });
  const handle = await f.api.play(definition); await flush();
  const pending = handle.pause(); await flush();
  const current = f.rows.get(handle.id);
  current.revision = 3; current.state = 'cancelled'; f.emit();
  assert.equal(handle.revision, 3); assert.equal(handle.state, 'cancelled');
  release(); const receipt = await pending;
  assert.equal(receipt.revision, 2); assert.equal(receipt.state, 'paused');
  assert.equal(handle.revision, 3); assert.equal(handle.state, 'cancelled');
  assert.equal(f.store.presentations.get(handle.id).revision, 3);
  assert.equal(f.layers[0].removed, true); assert.deepEqual(f.errors, []);
  await f.life.close();
});

test('retry returns the original control receipt while retaining newer playback state', async () => {
  const f = fixture(), handle = await f.api.play(definition); await flush();
  const request = { expectedRevision: 1, requestId: 'same-pause-receipt' };
  const first = await handle.pause(request);
  await handle.resume();
  const retried = await handle.pause(request);
  assert.deepEqual(retried, first);
  assert.equal(handle.revision, 3); assert.equal(handle.state, 'playing');
  assert.equal(f.store.presentations.get(handle.id).revision, 3);
  assert.deepEqual(f.errors, []);
  await f.life.close();
});

test('an in-flight control receipt cannot resurrect a presentation removed from the audience', async () => {
  let release;
  const f = fixture({ transport: (data, result) => data.action === 'pause' ? new Promise(resolve => { release = () => resolve(result); }) : result });
  const handle = await f.api.play(definition); await flush();
  const pending = handle.pause(); await flush();
  f.rows.delete(handle.id); f.emit();
  assert.equal(await handle.finished, 'unavailable');
  release(); const receipt = await pending;
  assert.equal(receipt.state, 'paused');
  assert.equal(handle.state, 'unavailable'); assert.equal(handle.local, null);
  assert.equal(f.store.presentations.has(handle.id), false); assert.equal(f.layers[0].removed, true);
  assert.deepEqual(f.errors, []);
  await f.life.close();
});

test('reconnection does not start traffic for an unused module, including after an explicit clock query', async () => {
  const previous = globalThis.window, window = new EventTarget(); globalThis.window = window;
  const f = fixture();
  try {
    window.dispatchEvent(new Event('gravewright:connected')); await flush();
    assert.equal(f.sent.length, 0); assert.equal(f.count(), 0);
    await f.api.clock(); assert.equal(f.sent.length, 3);
    window.dispatchEvent(new Event('gravewright:connected')); await flush();
    assert.equal(f.sent.length, 3); assert.equal(f.count(), 0);
  } finally { await f.life.close(); globalThis.window = previous; }
});
