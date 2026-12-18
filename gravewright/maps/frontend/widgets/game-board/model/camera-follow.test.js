import test from 'node:test';
import assert from 'node:assert/strict';
import {cameraArea, followViewport} from './camera-follow.js';

const area = {left: 0, top: 0, right: 1000, bottom: 700};
test('a visible token leaves the viewport untouched', () => {
    assert.equal(followViewport({x: 10, y: 20, scale: 2}, {x: 200, y: 100}, area), undefined);
});
test('edge follow changes only the needed axis and never changes zoom', () => {
    assert.deepEqual(followViewport({x: 10, y: 20, scale: 2}, {x: 500, y: 100}, area),
        {x: -48, y: 20, scale: 2});
    assert.deepEqual(followViewport({x: 10, y: 20, scale: 2}, {x: -100, y: 400}, area),
        {x: 248, y: -148, scale: 2});
});
test('safe area reserves the top bar, lateral tools and sidebar', () => {
    const safe = cameraArea({width: 1000, height: 700}, [
        {left: 0, top: 0, right: 1000, bottom: 37},
        {left: 0, top: 200, right: 47, bottom: 500},
        {left: 680, top: 37, right: 1000, bottom: 700},
    ]);
    assert.deepEqual(safe, {left: 47, top: 37, right: 680, bottom: 700});
    assert.deepEqual(followViewport({x: 0, y: 0, scale: 1}, {x: 700, y: 400}, safe),
        {x: -68, y: 0, scale: 1});
});
test('floating bottom dock is reserved; offscreen chrome is ignored', () => {
    assert.deepEqual(cameraArea({width: 1000, height: 700}, [
        {left: 200, top: 630, right: 800, bottom: 690},
        {left: 1000, top: 37, right: 1320, bottom: 700},
    ]), {left: 0, top: 0, right: 1000, bottom: 630});
});
test('large or zoomed tokens keep their whole body clear of the boundary', () => {
    assert.deepEqual(followViewport({x: 0, y: 0, scale: 3},
        {x: 300, y: 100, halfWidth: 35, halfHeight: 70}, area), {x: -53, y: 0, scale: 3});
});
test('narrow viewports and invalid geometry remain bounded', () => {
    assert.deepEqual(followViewport({x: 0, y: 0, scale: 1}, {x: 99, y: 99},
        {left: 0, top: 0, right: 80, bottom: 80}), {x: -39, y: -39, scale: 1});
    assert.equal(followViewport({x: 0, y: 0, scale: 1}, {x: NaN, y: 1}, area), undefined);
    assert.equal(followViewport({x: 0, y: 0, scale: 1}, {x: 1, y: 1}, {...area, right: 0}), undefined);
});
