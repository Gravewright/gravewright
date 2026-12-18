import test from 'node:test';
import assert from 'node:assert/strict';
import {TokenCamera} from './token-camera.js';

const grid = {x: 15, y: -10, cell: 70};
const hero = {id: 'hero', gridX: 1, gridY: 2, cells: 2, heightCells: 1, canControl: true};
const other = {...hero, id: 'other'};
const state = (rows = [hero], extra = {}) => ({interactive: true, displayed: rows, selected: ['hero'],
    route: [], walking: false, dragging: false, ...extra});

test('selection alone is stationary; actual movement follows the scaled and offset center', () => {
    const camera = new TokenCamera();
    assert.equal(camera.update(state(), grid), undefined);
    assert.equal(camera.update(state([{...hero, version: 2}]), grid), undefined);
    assert.deepEqual(camera.update(state([{...hero, gridX: 2}]), grid), {x: 225, y: 165, halfWidth: 70, halfHeight: 35});
    assert.equal(camera.update(state([{...hero, gridX: 2}]), grid), undefined);
});
test('dragging retains the pointer anchor and reframes on release', () => {
    const camera = new TokenCamera();
    camera.update(state(), grid);
    assert.equal(camera.update(state([{...hero, gridX: 4}], {dragging: true}), grid), undefined);
    assert.deepEqual(camera.update(state([{...hero, gridX: 4}]), grid), {x: 365, y: 165, halfWidth: 70, halfHeight: 35});
});
test('multiple selection has one stable target even when token ordering changes', () => {
    const camera = new TokenCamera(), extra = {selected: ['hero', 'other']};
    camera.update(state([hero, other], extra), grid);
    assert.equal(camera.update(state([{...other, gridX: 9}, hero], extra), grid), undefined);
    assert.deepEqual(camera.update(state([other, {...hero, gridX: 2}], extra), grid), {x: 225, y: 165, halfWidth: 70, halfHeight: 35});
});
test('foreign, hidden, deselected, marquee and planning tokens cannot move the camera', () => {
    for (const extra of [{selected: []}, {interactive: false}, {marquee: {}}, {route: [{}]}]) {
        const camera = new TokenCamera();
        camera.update(state(), grid);
        assert.equal(camera.update(state([{...hero, gridX: 5}], extra), grid), undefined);
    }
    for (const changes of [{canControl: false}, {hidden: true}]) {
        const camera = new TokenCamera();
        camera.update(state(), grid);
        assert.equal(camera.update(state([{...hero, gridX: 5, ...changes}]), grid), undefined);
    }
});
test('executing routes and GM-controlled hidden tokens can be followed', () => {
    const camera = new TokenCamera(), options = {route: [{}], walking: true};
    camera.update(state([{...hero, hidden: true}], options), grid, true);
    assert.deepEqual(camera.update(state([{...hero, hidden: true, gridX: 2}], options), grid, true), {x: 225, y: 165, halfWidth: 70, halfHeight: 35});
});
