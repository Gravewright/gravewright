import test from 'node:test';
import assert from 'node:assert/strict';
import {explorationKey, packExploration, unpackExploration} from './exploration-memory.js';

test('exploration is isolated by viewer, campaign, map, dimensions and GM preview', () => {
    const state = {viewerId: 'user', containerId: 'campaign', blockId: 'block', sceneId: 'scene'};
    const key = explorationKey(state, 400, 300, false);
    for (const field of Object.keys(state))
        assert.notEqual(explorationKey({...state, [field]: 'other'}, 400, 300, false), key);
    assert.notEqual(explorationKey(state, 300, 400, false), key);
    assert.notEqual(explorationKey(state, 400, 300, true), key);
});

test('packed coverage round trips partial bytes without storing color or image data', () => {
    const pixels = new Uint8ClampedArray(37 * 4);
    for (let i = 0; i < 37; i++) {
        pixels[i * 4] = 123;
        pixels[i * 4 + 3] = i % 3 ? 255 : 0;
    }
    const encoded = packExploration(pixels);
    assert.equal(atob(encoded).length, 5);
    const restored = new Uint8ClampedArray(pixels.length);
    unpackExploration(encoded, restored);
    for (let i = 0; i < 37; i++) {
        assert.equal(restored[i * 4 + 3], pixels[i * 4 + 3]);
        assert.equal(restored[i * 4], 255);
    }
    assert.throws(() => unpackExploration('AA==', restored), /size/);
});
