import test from 'node:test';
import assert from 'node:assert/strict';
import { RememberedImages, sameView } from './remembered-images.js';

const chest = { id: 'chest', src: '/chest', x: 100, y: 100, natural_width: 20, natural_height: 20, scale: 1, rotation: 0 };
const table = { ...chest, id: 'table', src: '/table', x: 300 };
const around = (x, y, reach) => Float64Array.from([x - reach, y - reach, x + reach, y - reach, x + reach, y + reach, x - reach, y + reach]);

test('an image out of sight stays as last seen until its place is seen without it', () => {
    const memory = new RememberedImages();
    const both = [chest, table];
    assert.equal(memory.update('scene', both, true), both);
    const later = [table], merged = memory.update('scene', later, true);
    assert.deepEqual(merged, [table, { ...chest, remembered: true }]);
    assert.equal(memory.update('scene', later, true), merged);
    assert.equal(memory.forget([around(300, 100, 40)]), false);
    assert.equal(memory.forget([around(105, 105, 40)]), true);
    assert.deepEqual(memory.images, [table]);
});

test('a returning image replaces its memory', () => {
    const memory = new RememberedImages();
    memory.update('scene', [chest], true);
    memory.update('scene', [], true);
    const moved = [{ ...chest, x: 500 }];
    assert.equal(memory.update('scene', moved, true), moved);
});

test('another scene or a disabled option starts empty', () => {
    const memory = new RememberedImages(), none = [];
    memory.update('scene', [chest], true);
    assert.equal(memory.update('other', none, true), none);
    memory.update('scene', [chest], true);
    assert.equal(memory.update('scene', none, false), none);
    assert.equal(memory.update('scene', none, true), none);
});

test('a view matches the one the server answered for by its places', () => {
    const served = [{ x: 10, y: 20, radius: 0, elevation: 0 }];
    assert.equal(sameView([{ sourceId: 'a', x: 10.01, y: 20, radius: 0 }], served), true);
    assert.equal(sameView([{ sourceId: 'a', x: 45, y: 20, radius: 0 }], served), false);
    assert.equal(sameView([], served), false);
});

test('removed generated floors are not remembered', () => {
    const memory = new RememberedImages(), none = [];
    memory.update('scene', [{ ...chest, surfacePlane: { group: 'a' } }], true);
    assert.equal(memory.update('scene', none, true), none);
});
