import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { bundledAssetPacks, bundledAssetUrl, bundledAssetFile } from './bundled-assets.js';

const catalog = JSON.parse(await readFile(new URL('./bundled-assets/catalog.json', import.meta.url)));

test('bundled images retain reviewed provenance, roles, dimensions and original bytes', async () => {
    const ids = new Set();
    const files = new Set();
    assert.equal(bundledAssetPacks.length, catalog.packs.length);
    for (const pack of bundledAssetPacks) {
        assert.ok(!ids.has(pack.id)); ids.add(pack.id);
        const recorded = catalog.packs.find(item => item.id === pack.id);
        assert.equal(recorded.role, pack.role);
        assert.equal(recorded.assets.length, pack.assets.length);
        assert.ok(['CC0-1.0', 'CC-BY-3.0', 'CC-BY-SA-3.0'].includes(pack.license));
        const source = catalog.sources.find(source => source.id === recorded.sourceId);
        assert.equal(source.source, pack.source);
        assert.equal(source.author, pack.author);
        assert.equal(source.license, pack.license);
        for (const asset of pack.assets) {
            assert.match(asset.file, /^[a-z0-9-]+\/[a-z0-9_-]+\.(png|jpg|webp)$/);
            assert.ok(!files.has(asset.file), asset.file); files.add(asset.file);
            assert.ok(['floor', 'wall', 'door', 'decoration'].includes(asset.role || pack.role));
            const bytes = await readFile(new URL(bundledAssetUrl(asset)));
            const original = recorded.assets.find(entry => entry.file === asset.file);
            assert.equal(asset.name, original.name);
            assert.equal(asset.role || pack.role, original.role || recorded.role);
            assert.ok(original.width > 0 && original.height > 0);
            if (asset.file.endsWith('.png')) {
                assert.equal(bytes.subarray(0, 8).toString('hex'), '89504e470d0a1a0a');
                assert.equal(bytes.readUInt32BE(16), original.width);
                assert.equal(bytes.readUInt32BE(20), original.height);
            } else if (asset.file.endsWith('.jpg')) {
                assert.equal(bytes.subarray(0, 2).toString('hex'), 'ffd8');
            }
            assert.equal(createHash('sha256').update(bytes).digest('hex'), original.sha256);
        }
    }
});

test('every source retains its license and attribution with verified checksums', async () => {
    const credits = await readFile(new URL('./bundled-assets/CREDITS.html', import.meta.url), 'utf8');
    for (const source of catalog.sources) {
        assert.ok(credits.includes(source.source));
        for (const prefix of ['license', 'sourceNotice', 'upstreamLicense']) {
            if (!source[prefix + 'File']) continue;
            const bytes = await readFile(new URL('../../../../../' + source[prefix + 'File'], import.meta.url));
            assert.equal(createHash('sha256').update(bytes).digest('hex'), source[prefix + 'Sha256']);
        }
    }
});

test('photographic textures retain JPEG type and extension during installation', async () => {
    const asset = bundledAssetPacks.flatMap(pack => pack.assets).find(asset => asset.file.endsWith('.jpg'));
    assert.ok(asset);
    const file = await bundledAssetFile(asset, undefined, async () => new Response(new Blob(['image'], { type: 'image/jpeg' })));
    assert.equal(file.name, asset.name + '.jpg');
    assert.equal(file.type, 'image/jpeg');
    await assert.rejects(bundledAssetFile(asset, undefined, async () => new Response(new Blob(['wrong'], { type: 'image/png' }))), /Could not load an included image/);
});

test('included files preserve name, PNG MIME type and cancellation in the normal import flow', async () => {
    const asset = bundledAssetPacks[0].assets[0], controller = new AbortController();
    const file = await bundledAssetFile(asset, controller.signal, async (url, options) => {
        assert.equal(url, bundledAssetUrl(asset));
        assert.equal(options.signal, controller.signal);
        assert.equal(options.credentials, 'same-origin');
        return new Response(new Blob(['image'], { type: 'image/png' }));
    });
    assert.equal(file.name, asset.name + '.png');
    assert.equal(file.type, 'image/png');
    assert.equal(file.size, 5);
});

test('missing or replaced image responses report a useful error before uploading', async () => {
    const asset = bundledAssetPacks[0].assets[0];
    for (const response of [new Response('missing', { status: 404 }), new Response('<html>'),
        new Response(new Blob([], { type: 'image/png' }))]) {
        await assert.rejects(bundledAssetFile(asset, undefined, async () => response), /Could not load an included image/);
    }
    await assert.rejects(bundledAssetFile(asset, undefined, async () => {
        throw new DOMException('Aborted', 'AbortError');
    }), { name: 'AbortError' });
});
