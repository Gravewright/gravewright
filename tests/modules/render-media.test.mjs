import test from 'node:test';
import assert from 'node:assert/strict';
import { RenderMedia, MediaPlayback, decodeMedia } from '../../gravewright/modules/static/gravewright_modules/render-media.js';
import { Lifetime } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';
import { FRONTEND_CONTRACT } from '../../gravewright/modules/static/gravewright_modules/frontend-contract.js';

globalThis.location = new URL('https://table.test/game');
const module = () => ({ life: new Lifetime() });
const fails = code => error => error.code === code;
const atlas = { type: 'atlas', url: '/atlas.png', fps: 2,
  frames: [{ x: 0, y: 0, width: 16, height: 16 }, { x: 16, y: 0, width: 16, height: 16 }], clips: { reverse: [1, 0] } };
function decoded(dispose = () => {}) { return { width: 32, height: 16, duration: 2000, bytes: 10, image: {}, address: 'blob:fixture', dispose }; }

test('managed sources share bytes, enforce ownership and outlive released handles while displayed', async () => {
  let loads = 0, disposed = 0;
  const pool = new RenderMedia(async () => { loads++; return decoded(() => disposed++); }), a = module(), b = module();
  const first = pool.load(a, atlas), second = pool.load(b, atlas);
  await Promise.all([first.ready, second.ready]);
  assert.equal(loads, 1); assert.equal(pool.pixels, 512);
  assert.throws(() => pool.retain(b, first, 'atlas'), fails('invalid_data'));
  const held = pool.retain(a, first, 'atlas');
  first.release(); second.release();
  assert.equal(disposed, 0); assert.equal(pool.records.size, 1);
  assert.throws(() => pool.retain(a, first, 'atlas'), fails('invalid_data'));
  held.release(); assert.equal(disposed, 1); assert.equal(pool.pixels, 0);
  first.release(); await a.life.close(); await b.life.close(); assert.equal(disposed, 1);
});

test('URLs, atlas bounds, frame indices and resource quotas fail before display', async () => {
  const pool = new RenderMedia(async () => decoded()), owner = module();
  for (const url of ['https://foreign.test/a.png', 'data:image/png;base64,a', 'javascript:alert(1)'])
    assert.throws(() => pool.load(owner, { ...atlas, url }), fails('invalid_data'));
  assert.throws(() => pool.load(owner, { ...atlas, clips: { bad: [8] } }), fails('invalid_data'));
  const oversized = pool.load(owner, { ...atlas, clips: {}, frames: [{ x: 30, y: 0, width: 16, height: 16 }] });
  await assert.rejects(oversized.ready, fails('invalid_data')); oversized.release();
  for (let index = 0; index < FRONTEND_CONTRACT.modules.limits.renderMedia; index++) pool.load(owner, atlas);
  assert.throws(() => pool.load(owner, atlas), fails('limit'));
  await owner.life.close(); assert.equal(pool.records.size, 0);
});

test('disposing a pending source aborts it and destroys a late decode', async () => {
  let complete, signal, disposed = 0;
  const pool = new RenderMedia((_url, _type, incoming) => { signal = incoming; return new Promise(resolve => { complete = resolve; }); });
  const owner = module(), source = pool.load(owner, atlas);
  await Promise.resolve(); await owner.life.close(); assert.equal(signal.aborted, true);
  complete(decoded(() => disposed++));
  await assert.rejects(source.ready, fails('cancelled'));
  assert.equal(disposed, 1); assert.equal(pool.pixels, 0);
});

test('pixel budget includes decoded sources and per-object canvases', async () => {
  const pool = new RenderMedia(async () => ({ ...decoded(), width: 4096, height: 4096 })), owner = module();
  const sources = Array.from({ length: 4 }, (_, index) => pool.load(owner, { type: 'image', url: `/image${index}.png` }));
  await Promise.all(sources.map(source => source.ready));
  assert.throws(() => pool.reserve(1), fails('limit'));
  const extra = pool.load(owner, { type: 'image', url: '/extra.png' });
  await assert.rejects(extra.ready, fails('limit'));
  await owner.life.close(); assert.equal(pool.pixels, 0);
});

test('atlas clips seek exact frames, pause when hidden and dispose their canvas budget', async () => {
  const original = globalThis.document, draws = [];
  globalThis.document = { createElement: () => ({ width: 0, height: 0, getContext: () => ({ drawImage: (...args) => draws.push(args) }) }) };
  try {
    const pool = new RenderMedia(async () => decoded()), owner = module(), handle = pool.load(owner, atlas);
    const held = pool.retain(owner, handle, 'atlas');
    const playback = new MediaPlayback(held.record, { clip: 'reverse', loop: true }, () => {}, () => false);
    await playback.ready; assert.equal(draws.at(-1)[1], 16);
    await playback.play(); playback.advance(500); assert.equal(draws.at(-1)[1], 0);
    await playback.visibility(false); playback.advance(500); assert.equal(playback.elapsed, 500);
    await playback.visibility(true); playback.advance(500); assert.equal(playback.elapsed, 0);
    await playback.seek(750); assert.equal(draws.at(-1)[1], 0);
    playback.pause(); playback.advance(100); assert.equal(playback.elapsed, 750);
    playback.close(); held.release(); handle.release(); assert.equal(pool.pixels, 0);
    assert.throws(() => playback.pause(), fails('stale_context'));
  } finally { globalThis.document = original; }
});

test('decoder rejects foreign content types and oversized authenticated responses', async () => {
  const original = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response('no', { headers: { 'Content-Type': 'text/html' } });
    await assert.rejects(decodeMedia('/a', 'video', new AbortController().signal), fails('invalid_data'));
    globalThis.fetch = async () => new Response('no', { headers: { 'Content-Type': 'video/webm', 'Content-Length': '999999999' } });
    await assert.rejects(decodeMedia('/a', 'video', new AbortController().signal), fails('limit'));
  } finally { globalThis.fetch = original; }
});
