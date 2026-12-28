import test from 'node:test';
import assert from 'node:assert/strict';
import { canContain, layerOrder, layerPath, layersBelow } from '../../gravewright/maps/static/gravewright_maps/map-layers.js';

const maps = [{ id: 'dungeon', parentId: 'forest' }, { id: 'world', parentId: null }, { id: 'inn', parentId: null },
  { id: 'land', parentId: 'world' }, { id: 'forest', parentId: 'land' }, { id: 'isles', parentId: 'world' }];
const ids = rows => rows.map(row => row.id);

test('the way to a map starts at the largest one', () => {
  assert.deepEqual(ids(layerPath(maps, 'dungeon')), ['world', 'land', 'forest', 'dungeon']);
  assert.deepEqual(ids(layerPath(maps, 'inn')), ['inn']);
  assert.deepEqual(layerPath(maps, 'gone'), []);
});

test('everything below a map is found once', () => {
  assert.deepEqual(ids(layersBelow(maps, 'world')).sort(), ['dungeon', 'forest', 'isles', 'land']);
  assert.deepEqual(layersBelow(maps, 'dungeon'), []);
});

test('each map is followed by its layers', () => {
  assert.deepEqual(layerOrder(maps).map(({ map, depth }) => `${depth}${map.id}`),
    ['0world', '1land', '2forest', '3dungeon', '1isles', '0inn']);
  // A layer whose larger map is missing from the list is shown on its own.
  assert.deepEqual(layerOrder(maps.filter(map => map.id !== 'world')).map(({ map }) => map.id), ['inn', 'land', 'forest', 'dungeon', 'isles']);
});

test('a circular list does not hang the page', () => {
  const loop = [{ id: 'a', parentId: 'b' }, { id: 'b', parentId: 'a' }];
  assert.equal(layerPath(loop, 'a').length, 2);
  assert.deepEqual(ids(layersBelow(loop, 'a')), ['b']);
});

test('a map cannot go inside itself or beyond the deepest level', () => {
  assert.equal(canContain(maps, 'inn', 'forest'), true);
  assert.equal(canContain(maps, 'world', 'inn'), true);
  assert.equal(canContain(maps, 'forest', 'forest'), false);
  assert.equal(canContain(maps, 'dungeon', 'land'), false);
  assert.equal(canContain(maps, 'gone', 'inn'), false);
  const chain = Array.from({ length: 7 }, (_, index) => ({ id: `m${index}`, parentId: index ? `m${index - 1}` : null }));
  const rows = [...chain, { id: 'top', parentId: null }, { id: 'low', parentId: 'top' }];
  assert.equal(canContain(rows, 'm6', 'low'), true);
  assert.equal(canContain(rows, 'm6', 'top'), false);
  assert.equal(canContain(rows, 'm5', 'top'), true);
});
