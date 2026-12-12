import test from 'node:test';
import assert from 'node:assert/strict';
import { moduleAssetPlan, createModuleAssetInstaller } from './module-assets.js';

const response = (id = 'new') => ({ assets: [{ id, name: 'Image', url: '/image.png', width: 32, height: 32 }],
    classifications: [{ assetId: id, name: 'Module name', role: 'floor', collection: 'Pack', family: 'Stone' }] });

test('module packs preserve current classifications and avoid incompatible families', () => {
    const current = [{ assetId: 'existing', role: 'wall', name: 'My name', family: 'Stone', collection: 'My collection' }];
    const incoming = response();
    incoming.assets.push(...response('existing').assets);
    incoming.classifications.push(...response('existing').classifications);
    const before = structuredClone(current);
    assert.deepEqual(moduleAssetPlan(current, incoming, 2), [{ assetId: 'new', role: 'floor', name: 'Module name', collection: 'Pack' }]);
    assert.deepEqual(current, before);
});

test('runtime asset limits are atomic above the legacy cap and at lower limits', () => {
    const current = Array.from({ length: 256 }, (_, i) => ({ assetId: String(i), role: 'floor' }));
    assert.equal(moduleAssetPlan(current, response(), 512).length, 1);
    assert.throws(() => moduleAssetPlan(current, response(), 256), /too many assets/);
    assert.equal(current.length, 256);
    assert.throws(() => moduleAssetPlan(current.slice(0, 1), response(), 1), /too many assets/);
});

test('invalid responses do not partially modify the project', () => {
    const incoming = response();
    incoming.classifications.push({ assetId: 'missing', role: 'floor' });
    const current = [];
    assert.throws(() => moduleAssetPlan(current, incoming, 10), /invalid asset metadata/);
    assert.deepEqual(current, []);
});

class Element extends EventTarget {
    value = ''; hidden = false; textContent = ''; disabled = false;
    setAttribute(name, value) { this[name] = value; }
    removeAttribute(name) { delete this[name]; }
    replaceChildren(...children) { this.children = children; }
    focus() { this.focused = true; }
}
const settle = async () => { for (let i = 0; i < 4; i++) await new Promise(resolve => setImmediate(resolve)); };
const click = element => element.dispatchEvent(new Event('click'));
const submit = element => element.dispatchEvent(new Event('submit', { cancelable: true }));

function fixture(overrides = {}) {
    globalThis.Option = class extends Element { constructor(text, value) { super(); this.textContent = text; this.value = value; } };
    const elements = new Map();
    const find = selector => { if (!elements.has(selector)) elements.set(selector, new Element()); return elements.get(selector); };
    const modal = new Element();
    modal.querySelector = find;
    modal.querySelectorAll = () => [find('[data-builder-module-pack-close]')];
    modal.close = () => modal.dispatchEvent(new Event('close'));
    const root = { querySelector(selector) {
        if (selector === '[data-builder-module-packs-template]') return { content: { firstElementChild: { cloneNode: () => modal } } };
        return find(selector);
    } };
    let busy = false, commits = 0;
    const calls = [], listCalls = [], abort = new AbortController();
    const state = { limits: { maxAssets: 10 }, document: { assets: [] }, assets: [] };
    const pack = { id: 'pack', moduleId: 'module', version: '1.0.0', name: 'Pack', author: 'Artist', license: 'CC0', assetCount: 1 };
    const installer = createModuleAssetInstaller({ root, state, t: (key, values = {}) => key.replace(/\{(\w+)\}/g, (_, name) => values[name]),
        signal: abort.signal, listPacks: async options => {
            listCalls.push(options);
            return overrides.listPacks ? overrides.listPacks(options) : { packs: [pack] };
        },
        importPack: async (...args) => { calls.push(args); return overrides.importPack ? overrides.importPack(...args) : response(); },
        commit: () => { commits++; }, refreshLibrary: overrides.refreshLibrary || (async () => {}),
        library: { renderAssets() {} }, modals: { current: null, mount: value => value },
        isBusy: () => busy, isDisposed: () => abort.signal.aborted, beforeOpen() {},
        setBusy: value => { busy = value; }, renderLayers() {} });
    return { installer, state, pack, find, modal, calls, listCalls, abort, get commits() { return commits; }, get busy() { return busy; } };
}

test('installer rejects over-cap packs before creating server files', async () => {
    const f = fixture(); f.state.limits.maxAssets = 1; f.state.document.assets.push({ assetId: 'old', role: 'floor' });
    f.installer.open(); await settle(); submit(f.find('form')); await settle();
    assert.equal(f.calls.length, 0); assert.equal(f.commits, 0);
    assert.match(f.find('[role=alert]').textContent, /0 available/);
    f.abort.abort();
});

test('network retries reuse the operation UUID across modal reopen', async () => {
    let attempts = 0;
    const f = fixture({ importPack: async () => { if (++attempts === 1) throw new TypeError('Network unavailable'); return response(); } });
    f.installer.open(); await settle(); submit(f.find('form')); await settle();
    assert.equal(f.busy, false); assert.equal(f.commits, 0);
    f.modal.close(); f.installer.open(); await settle(); submit(f.find('form')); await settle();
    assert.equal(f.calls.length, 2); assert.equal(f.calls[0][1], f.calls[1][1]);
    assert.match(f.calls[0][1], /^[0-9a-f-]{36}$/);
    assert.equal(f.commits, 1); assert.equal(f.state.document.assets.length, 1);
    f.abort.abort();
});

test('reloaded full projects can import an already attached pack without duplicate metadata', async () => {
    const f = fixture();
    f.state.limits.maxAssets = 1;
    f.state.document.assets.push({ assetId: 'new', role: 'wall', name: 'My name' });
    f.state.assets.push({ ...response().assets[0], builder: { pack: { moduleId: f.pack.moduleId, version: f.pack.version, id: f.pack.id } } });
    f.installer.open(); await settle(); submit(f.find('form')); await settle();
    assert.equal(f.calls.length, 1); assert.equal(f.commits, 0);
    assert.deepEqual(f.state.document.assets, [{ assetId: 'new', role: 'wall', name: 'My name' }]);
    assert.equal(f.state.assets.length, 1);
    assert.equal(f.find('[data-builder-module-pack-submit]').disabled, true);
    f.abort.abort();
});

test('campaign pack images outside this project do not reduce required slots', async () => {
    const f = fixture();
    f.state.limits.maxAssets = 1;
    f.state.document.assets.push({ assetId: 'old', role: 'floor' });
    f.state.assets.push({ ...response().assets[0], builder: { pack: { moduleId: f.pack.moduleId, version: f.pack.version, id: f.pack.id } } });
    f.installer.open(); await settle(); submit(f.find('form')); await settle();
    assert.equal(f.calls.length, 0); assert.equal(f.commits, 0);
    assert.match(f.find('[role=alert]').textContent, /1 asset slots/);
    f.abort.abort();
});

test('images from an earlier module version still require room for the new version', async () => {
    const f = fixture();
    f.state.limits.maxAssets = 1;
    f.state.document.assets.push({ assetId: 'new', role: 'floor' });
    f.state.assets.push({ ...response().assets[0], builder: { pack: { moduleId: f.pack.moduleId, version: '0.1.0', id: f.pack.id } } });
    f.installer.open(); await settle(); submit(f.find('form')); await settle();
    assert.equal(f.calls.length, 0); assert.equal(f.commits, 0);
    f.abort.abort();
});

test('library refresh retry does not import again or commit the same metadata twice', async () => {
    let refreshes = 0;
    const f = fixture({ refreshLibrary: async () => { if (++refreshes === 1) throw new Error('Refresh unavailable'); } });
    f.installer.open(); await settle(); submit(f.find('form')); await settle();
    assert.equal(f.calls.length, 1); assert.equal(f.commits, 1);
    submit(f.find('form')); await settle();
    assert.equal(f.calls.length, 1); assert.equal(f.commits, 1); assert.equal(refreshes, 2);
    assert.equal(f.state.assets.length, 1); assert.equal(f.state.document.assets.length, 1);
    assert.equal(f.find('[data-builder-module-pack-submit]').disabled, true);
    f.abort.abort();
});

test('closing during catalog loading cancels the supplied request signal', async () => {
    let resolve;
    const f = fixture({ listPacks: () => new Promise(done => { resolve = done; }) });
    f.installer.open(); await settle();
    assert.equal(f.listCalls[0].signal.aborted, false);
    f.modal.close();
    assert.equal(f.listCalls[0].signal.aborted, true);
    resolve({ packs: [f.pack] }); await settle();
    assert.equal(f.find('[data-builder-module-pack-select]').children, undefined);
    f.abort.abort();
});

test('disposing while import is pending prevents a late document change', async () => {
    let resolve;
    const f = fixture({ importPack: () => new Promise(done => { resolve = done; }) });
    f.installer.open(); await settle(); submit(f.find('form')); await settle();
    assert.equal(f.calls[0][2].signal.aborted, false);
    f.abort.abort();
    assert.equal(f.calls[0][2].signal.aborted, true);
    resolve(response()); await settle();
    assert.equal(f.commits, 0); assert.deepEqual(f.state.document.assets, []);
});
