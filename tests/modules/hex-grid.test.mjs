import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { HEX_RADIUS, HEX_ROW, HEX_TYPES, hexAt, hexCenter, hexDistance, hexLines } from '../../gravewright/maps/static/gravewright_maps/hex-grid.js';
import { calculateCalibration } from '../../gravewright/maps/static/gravewright_maps/calibration-model.js';

const cases = JSON.parse(readFileSync(new URL('../fixtures/hex-grid.json', import.meta.url), 'utf8'));
const near = (actual, expected, within = 1e-9) => assert.ok(Math.abs(actual - expected) <= within, `${actual} is not ${expected}`);

test('the browser and the server place hexagons alike', () => {
  for (const [type, q, r, x, y] of cases.centers) {
    const center = hexCenter(type, { q, r });
    near(center.x, x, 1e-6); near(center.y, y, 1e-6);
  }
  for (const [type, x, y, q, r] of cases.points) assert.deepEqual(hexAt(type, { x, y }), { q, r }, `${type} ${x} ${y}`);
  for (const [a, b, steps] of cases.distances) assert.equal(hexDistance({ q: a[0], r: a[1] }, { q: b[0], r: b[1] }), steps);
});

test('the six neighbors are one cell away and one step apart', () => {
  for (const type of HEX_TYPES) for (const [q, r] of [[1, 0], [0, 1], [-1, 1], [-1, 0], [0, -1], [1, -1]]) {
    const from = hexCenter(type, { q: 3, r: -2 }), to = hexCenter(type, { q: 3 + q, r: -2 + r });
    near(Math.hypot(to.x - from.x, to.y - from.y), 1);
    assert.equal(hexDistance({ q: 3, r: -2 }, { q: 3 + q, r: -2 + r }), 1);
  }
});

test('lines stay inside the map, draw each edge once and separate neighboring hexagons', () => {
  for (const type of HEX_TYPES) for (const [offsetX, offsetY] of [[0, 0], [13, 71], [-250, 333]]) {
    const grid = { type, cellSize: 50, offsetX, offsetY, width: 420, height: 310 }, edges = new Set();
    let total = 0;
    for (const line of hexLines(grid)) for (let i = 0; i < line.length - 2; i += 2) {
      const [ax, ay, bx, by] = line.slice(i, i + 4);
      for (const [value, limit] of [[ax, 420], [bx, 420], [ay, 310], [by, 310]]) assert.ok(value >= -1e-9 && value <= limit + 1e-9);
      total++; edges.add([[ax, ay], [bx, by]].map(p => p.map(v => (v + 0).toFixed(3).replace('-0.000', '0.000')).join()).sort().join(' '));
      // A step to each side of an edge lands on two different neighboring hexagons.
      const length = Math.hypot(bx - ax, by - ay); if (length < 1) continue;
      const side = sign => hexAt(type, { x: ((ax + bx) / 2 - sign * (by - ay) / length - offsetX) / 50, y: ((ay + by) / 2 + sign * (bx - ax) / length - offsetY) / 50 });
      assert.equal(hexDistance(side(1), side(-1)), 1);
    }
    assert.equal(edges.size, total);
    // Three edges belong to each hexagon, minus the ones cut away at the border.
    const hexes = 420 * 310 / (50 * 50 * HEX_ROW);
    assert.ok(total > hexes * 2.7 && total < hexes * 3.7, `${total} edges for ${hexes} hexagons`);
  }
});

const mark = (type, size, x, y, q, r, wobble = 0) => {
  const center = hexCenter(type, { q, r }), tall = 2 * HEX_RADIUS * size;
  const [width, height] = type === 'hex-vertical' ? [size, tall] : [tall, size];
  return { x: x + center.x * size - width / 2 + wobble, y: y + center.y * size - height / 2 - wobble, width: width + wobble, height: height - wobble };
};
test('three marked hexagons recover the printed grid', () => {
  for (const type of HEX_TYPES) for (const [size, x, y] of [[70, 0, 0], [48, 20, 60], [63.4, 10, 5]]) {
    const cells = [[0, 0], [4, 3], [5, 9]];
    const exact = calculateCalibration(cells.map(([q, r]) => mark(type, size, x, y, q, r)), type);
    near(exact.size, size, .1);
    // Any hexagon may be the first, so the origins may differ by whole hexagons only.
    const base = hexCenter(type, { q: 0, r: 0 }), moved = { x: (x - exact.offsetX) / size + base.x, y: (y - exact.offsetY) / size + base.y };
    const center = hexCenter(type, hexAt(type, moved));
    near(center.x, moved.x, .01); near(center.y, moved.y, .01);
    const loose = calculateCalibration(cells.map(([q, r], i) => mark(type, size, x, y, q, r, [2, -2, 1][i])), type);
    near(loose.size, size, size * .01);
  }
  assert.throws(() => calculateCalibration([[0, 0], [1, 0], [1, 0]].map(([q, r]) => mark('hex-vertical', 70, 0, 0, q, r)), 'hex-vertical'), /farther/);
  // A square grid is still measured as before.
  assert.deepEqual(calculateCalibration([[0, 0], [1, 1], [9, 6]].map(([x, y]) => ({ x: 10 + x * 70, y: 20 + y * 70, width: 70, height: 70 }))), { size: 70, offsetX: 10, offsetY: 20 });
});
