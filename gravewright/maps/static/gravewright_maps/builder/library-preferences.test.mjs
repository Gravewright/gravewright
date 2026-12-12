import test from 'node:test';
import assert from 'node:assert/strict';
import { libraryStorageKey, normalizeLibraryPreferences, recordRecent, assetDimensions } from './library-preferences.js';
import { createObjectSpray } from './productivity-model.js';
import { newDocument } from './model.js';
const a = '00000000-0000-4000-8000-000000000001', b = '00000000-0000-4000-8000-000000000002';

test('personal preferences reject malformed values and remain isolated between users and campaigns', () => {
    assert.notEqual(libraryStorageKey('one', 'campaign'), libraryStorageKey('two', 'campaign'));
    assert.notEqual(libraryStorageKey('one', 'campaign'), libraryStorageKey('one', 'another'));
    const value = normalizeLibraryPreferences({ favorites: [a, a, 4, '<script>'], recent: {}, view: 'bad', thumbnail: 99, collection: [] });
    assert.deepEqual(value, { favorites: [a], recent: [], view: 'all', thumbnail: 'medium', collection: '' });
    assert.equal(normalizeLibraryPreferences({ collection: 'Ink and wash' }).collection, 'Ink and wash');
});
test('recent usage de-duplicates with latest first without changing favorites or collection', () => {
    const original = normalizeLibraryPreferences({ favorites: [a], recent: [a, b], collection: 'Ink' });
    const result = recordRecent(original, [b, a, b]);
    assert.deepEqual(result.recent, [b, a]);
    assert.deepEqual(result.favorites, [a]); assert.equal(result.collection, 'Ink');
    assert.deepEqual(original.recent, [a, b]);
});
test('initial dimensions retain source aspect and honor native minimum sides', () => {
    assert.deepEqual(assetDimensions({ width: 96, height: 48 }, 4), { width: 4, height: 2 });
    assert.deepEqual(assetDimensions({ width: 48, height: 96 }, 6), { width: 3, height: 6 });
    assert.deepEqual(assetDimensions({ width: 96, height: 48 }, .05), { width: .1, height: .05 });
    assert.equal(assetDimensions({ width: 0, height: 96 }, 2), null);
    assert.equal(assetDimensions({ width: 96, height: 96 }, NaN), null);
});
test('spray uses member-specific dimensions without changing other brush settings', () => {
    const doc = newDocument();
    const spray = createObjectSpray(doc, { layerId: doc.layers[0].id, assetIds: [a], width: 1, height: 1,
        quantity: 1, spacing: 1, rotation: 0, dimensionsByAsset: { [a]: { width: 4, height: 2 } } });
    const result = spray.dab({ x: 10, y: 10 });
    assert.equal(result.items.length, 1);
    assert.equal(result.items[0].width, 4); assert.equal(result.items[0].height, 2);
    assert.equal(doc.decorations.length, 0);
});
