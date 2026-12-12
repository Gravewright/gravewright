import test from 'node:test';
import assert from 'node:assert/strict';
import { includedPackPlan, matchingIncludedAssets } from './workspace-import.js';
import { libraryAssetMatches } from './workspace-library.js';

const pack = { role: 'decoration', assets: [
    { file: 'pack/tree.png', name: 'Tree' },
    { file: 'pack/ground.jpg', name: 'Ground', role: 'floor' },
    { file: 'pack/gate.webp', name: 'Gate', role: 'door' },
] };

test('pack installation keeps individual image roles in mixed packs', () => {
    const plan = includedPackPlan(pack, new Map(), []);
    assert.deepEqual(plan.map(entry => entry.role), ['decoration', 'floor', 'door']);
    assert.ok(plan.every(entry => !entry.inProject && !entry.id));
});

test('retry skips installed images and reuses successful uploads not yet linked to the project', () => {
    const installed = new Map([['pack/tree.png', 'tree'], ['pack/ground.jpg', 'ground']]);
    const plan = includedPackPlan(pack, installed, [{ assetId: 'tree', role: 'decoration' }]);
    assert.equal(plan[0].inProject, true);
    assert.equal(plan[1].inProject, false);
    assert.equal(plan[1].id, 'ground');
    assert.equal(plan[2].id, undefined);
    const remaining = plan.filter(entry => !entry.inProject);
    assert.equal(remaining.length, 2);
    assert.equal(remaining.filter(entry => !entry.id).length, 1, 'Only the image with no upload receipt needs uploading.');
});

test('the same session can add existing library images to another project without uploading again', () => {
    const installed = new Map(pack.assets.map((asset, index) => [asset.file, 'id-' + index]));
    const plan = includedPackPlan(pack, installed, []);
    assert.ok(plan.every(entry => !entry.inProject && entry.id));
    assert.equal(includedPackPlan(pack, installed, plan.map(entry => ({ assetId: entry.id })))
        .filter(entry => !entry.inProject).length, 0);
});

test('included search combines image, collection and artist words and filters mixed roles', () => {
    const catalog = { ...pack, name: 'Forest', collection: 'Nature', author: 'João' };
    assert.deepEqual(matchingIncludedAssets(catalog, { query: ' joao TREE ', role: 'decoration' }).map(asset => asset.name), ['Tree']);
    assert.deepEqual(matchingIncludedAssets(catalog, { query: 'nature', role: 'floor' }).map(asset => asset.name), ['Ground']);
    assert.deepEqual(matchingIncludedAssets(catalog, { query: 'missing' }), []);
    assert.deepEqual(matchingIncludedAssets(catalog, { query: 'tree', role: 'floor' }), []);
});

test('library search finds renamed images by collection and family without requiring accents', () => {
    const asset = { name: 'file_001.png' }, metadata = { name: 'Árvore', collection: 'Nature', family: 'Forest' };
    assert.equal(libraryAssetMatches(asset, metadata, 'arvore nature'), true);
    assert.equal(libraryAssetMatches(asset, metadata, 'forest'), true);
    assert.equal(libraryAssetMatches(asset, metadata, 'missing'), false);
    assert.equal(libraryAssetMatches(asset, {}, 'file_001'), true);
});
