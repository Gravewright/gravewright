import assert from 'node:assert/strict';
import test from 'node:test';
import { CrossLevelRaster } from '../lib/cross-level-raster.js';

const turn = () => new Promise(resolve => setImmediate(resolve));
const cutout = { url: '/api/maps/scene/cross-level-raster?floor=upper&v=one', width: 1000, height: 1000 };

test('temporary failures allow the identical authorized cutout to be retried', async () => {
    const previous = { fetch, location: globalThis.location, warn: console.warn };
    let calls = 0;
    const warnings = [];
    globalThis.location = { href: 'https://table.test/game', origin: 'https://table.test' };
    globalThis.fetch = async () => { calls++; return new Response('', { status: 503 }); };
    console.warn = (...args) => warnings.push(args);
    const view = new CrossLevelRaster({ invalidate() {} });
    try {
        view.sync(cutout); await turn();
        view.sync(cutout); await turn();
        assert.equal(calls, 2);
        assert.equal(warnings.length, 2);
        assert.match(warnings[0][1].message, /503/);
    } finally { view.clear(); globalThis.fetch = previous.fetch; globalThis.location = previous.location; console.warn = previous.warn; }
});

test('revocation closes a late bitmap without attaching a stale layer', async () => {
    const previous = { fetch, location: globalThis.location, createImageBitmap: globalThis.createImageBitmap };
    let finish, closed = 0, layers = 0;
    let entered;
    const decoding = new Promise(resolve => { entered = resolve; });
    globalThis.location = { href: 'https://table.test/game', origin: 'https://table.test' };
    globalThis.fetch = async () => new Response(new Blob(['png']), { headers: { 'Content-Type': 'image/png' } });
    globalThis.createImageBitmap = () => new Promise(resolve => { finish = resolve; entered(); });
    const view = new CrossLevelRaster({ invalidate() {}, createLayer() { layers++; } });
    try {
        view.sync(cutout); await decoding;
        assert.equal(typeof finish, 'function');
        view.sync(null);
        finish({ width: 512, height: 512, close() { closed++; } });
        await turn();
        assert.equal(closed, 1);
        assert.equal(layers, 0);
    } finally { view.clear(); globalThis.fetch = previous.fetch; globalThis.location = previous.location; globalThis.createImageBitmap = previous.createImageBitmap; }
});
