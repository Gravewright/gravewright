import test from 'node:test';
import assert from 'node:assert/strict';
import { findRoute, measure, readCosts, steps } from '../../gravewright/maps/static/gravewright_maps/hexcrawl/travel-model.js';

const GRIDS = ['square', 'hex-vertical', 'hex-horizontal'].map(type => ({ type, cell: 50, x: 0, y: 0, width: 1000, height: 1000 }));
const all = () => true;
const keys = route => route?.map(({ q, r }) => `${q},${r}`);

test('a route on open ground is the shortest one, cell by cell', () => {
  for (const grid of GRIDS) for (const to of [{ q: 9, r: 2 }, { q: 2, r: 9 }, { q: 7, r: 6 }, { q: 1, r: 1 }]) {
    const from = { q: 3, r: 3 }, route = findRoute(grid, new Map(), all, from, to);
    assert.deepEqual([route[0], route.at(-1)], [from, to]);
    assert.equal(route.length - 1, steps(grid, from, to), grid.type);
    for (let i = 1; i < route.length; i++) assert.equal(steps(grid, route[i - 1], route[i]), 1);
  }
});

test('a straight line stays straight', () => {
  for (const grid of GRIDS) assert.deepEqual(keys(findRoute(grid, new Map(), all, { q: 1, r: 4 }, { q: 5, r: 4 })), ['1,4', '2,4', '3,4', '4,4', '5,4']);
});

test('hard ground is walked around, roads are followed and closed cells are never crossed', () => {
  for (const grid of GRIDS) {
    const from = { q: 1, r: 4 }, to = { q: 5, r: 4 };
    const swamp = readCosts([{ cost: 9, cells: [[4, 2, 4]] }]), around = findRoute(grid, swamp, all, from, to);
    assert.ok(measure(around, swamp, { pace: 1, turns: 1 }).cost < 9);
    const wall = readCosts([{ cost: 0, cells: Array.from({ length: 21 }, (_, r) => [r - 5, 3, 3]) }]);
    const bounded = ({ q, r }) => q >= 0 && q < 8 && r >= -5 && r <= 15;
    assert.equal(findRoute(grid, wall, bounded, from, to), undefined);
    assert.equal(findRoute(grid, wall, all, from, { q: 3, r: 4 }), undefined);
    const road = readCosts([{ cost: .1, cells: [[5, 0, 6]] }]);
    assert.ok(keys(findRoute(grid, road, all, { q: 0, r: 5 }, { q: 6, r: 5 })).every(key => key.endsWith(',5')));
  }
});

test('a route is measured in cells, movement and days, with the ends of its turns', () => {
  const route = Array.from({ length: 6 }, (_, q) => ({ q, r: 0 })), costs = readCosts([{ cost: 3, cells: [[0, 2, 2]] }]);
  assert.deepEqual(measure(route, costs, { pace: 2, turns: 2 }), { cells: 5, cost: 7, days: 1.75, unknown: 0, ends: [2, 4] });
  assert.deepEqual(measure(route, new Map(), { pace: 2, turns: 1, turn: .5, known: new Set(['0,0', '1,0', '2,0']) }),
    { cells: 5, cost: 5, days: 2.5, unknown: 3, ends: [1, 3, 5] });
});
