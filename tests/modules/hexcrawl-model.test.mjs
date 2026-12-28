import test from 'node:test';
import assert from 'node:assert/strict';
import { brush, cellUnder, createHexState, decode, encode, gridOf, heart, inside, keyOf, middle, outline } from '../../gravewright/maps/static/gravewright_maps/hexcrawl/model.js';

const map = type => ({ gridType: type, gridSize: 50, imageScale: 2, gridOffsetX: 10, gridOffsetY: 5, width: 1000, height: 800 });
const value = { version: 4,
  regions: [{ id: 'north', name: 'North', cells: [[2, 1, 2]] }], places: [{ q: 1, r: 2, name: 'Bridge', points: [] }] };

test('runs join neighbors and survive a round trip', () => {
  const keys = new Set(['3,2', '1,2', '2,2', '-1,0', '5,2']);
  assert.deepEqual(encode(keys), [[0, -1, -1], [2, 1, 3], [2, 5, 5]]);
  assert.deepEqual(new Set(decode(encode(keys))), keys);
});

test('a scene is square unless it says otherwise', () => {
  assert.equal(gridOf(map('square')).type, 'square');
  assert.equal(gridOf(map(undefined)).type, 'square');
  assert.deepEqual(gridOf(map('hex-vertical')), { type: 'hex-vertical', cell: 100, x: 20, y: 10, width: 1000, height: 800 });
});

test('the brush paints whole hexagons without gaps along a stroke', () => {
  for (const type of ['hex-vertical', 'hex-horizontal']) {
    const grid = gridOf(map(type)), start = middle(grid, { q: 1, r: 1 }), end = middle(grid, { q: 5, r: 1 });
    assert.deepEqual([...brush(grid, start, start, 1)], ['1,1']);
    assert.equal(brush(grid, start, start, 3).size, 7);
    assert.deepEqual([...brush(grid, start, end, 1)].sort(), ['1,1', '2,1', '3,1', '4,1', '5,1']);
    assert.equal(brush(grid, { x: -900, y: -900 }, { x: -900, y: -900 }, 3).size, 0);
  }
});

test('the border of a region has no inner lines and keeps its holes', () => {
  const grid = gridOf(map('hex-vertical')), rings = path => path.split('M').length - 1, points = path => path.split('L').length - 1 + rings(path);
  assert.deepEqual([rings(outline(grid, ['3,3'])), points(outline(grid, ['3,3']))], [1, 6]);
  assert.equal(points(outline(grid, ['3,3', '4,3'])), 10);
  const ring = ['4,3', '3,4', '2,4', '2,3', '3,2', '4,2'];
  assert.equal(rings(outline(grid, ring)), 2);
  assert.equal(rings(outline(grid, ['3,3', '7,3'])), 2);
  assert.deepEqual(heart(grid, [...ring, '3,3']), middle(grid, { q: 3, r: 3 }));
});

test('regions and places are found by their cells', () => {
  const state = createHexState(value);
  assert.equal(state.regionAt.get('2,2'), 'north');
  assert.equal(state.places.get(keyOf({ q: 1, r: 2 })).name, 'Bridge');
});

test('squares have cells, a square brush and a border of their own', () => {
  const grid = gridOf(map('square')), at = (q, r) => middle(grid, { q, r });
  assert.deepEqual(at(0, 0), { x: 70, y: 60 });
  assert.deepEqual(cellUnder(grid, { x: 119, y: 111 }), { q: 0, r: 1 });
  assert.deepEqual(['-1,-1', '9,7', '10,7', '9,8', '-2,0'].map(key => { const [q, r] = key.split(',').map(Number); return inside(grid, { q, r }); }), [true, true, false, false, false]);
  assert.deepEqual([...brush(grid, at(3, 3), at(3, 3), 1)], ['3,3']);
  assert.deepEqual([...brush(grid, at(1, 1), at(4, 1), 1)].sort(), ['1,1', '2,1', '3,1', '4,1']);
  assert.deepEqual(encode(brush(grid, at(3, 3), at(3, 3), 3)), [[2, 2, 4], [3, 2, 4], [4, 2, 4]]);
  const corner = { x: at(3, 3).x + 45, y: at(3, 3).y + 45 };
  assert.deepEqual(encode(brush(grid, corner, corner, 2)), [[3, 3, 4], [4, 3, 4]]);
  assert.equal(outline(grid, ['0,0']).split('L').length, 4);
  // Two squares that share only a corner keep all their sides.
  assert.equal(outline(grid, ['1,1', '2,2']).match(/[ML]/g).length, 8);
  const ring = ['1,1', '2,1', '3,1', '1,2', '3,2', '1,3', '2,3', '3,3'];
  assert.equal(outline(grid, ring).split('Z').length - 1, 2);
  assert.deepEqual(heart(grid, [...ring, '2,2']), at(2, 2));
});
