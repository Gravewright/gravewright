import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { HEX_TYPES, growOutline, hexAt, hexCenter, hexCorners, hexDistance, hexLength, hexOutline, hexPlace, hexesAround, hexesUnder, snapPoint } from '../../gravewright/maps/static/gravewright_maps/hex-grid.js';
import { arrowStep, movementBlocked, position } from '../../gravewright/maps/frontend/features/tokens/model/token-interaction.js';
import { suggestTokenRoute } from '../../gravewright/maps/frontend/features/tokens/model/token-pathfinding.js';
import { routeMeasurements } from '../../gravewright/maps/frontend/features/tokens/model/token-route.js';
import { dragMeasure, exactLength, summary } from '../../gravewright/maps/frontend/features/measurement/model/measurement.js';
import { snap } from '../../gravewright/maps/frontend/features/walls/model/walls.js';

const cases = JSON.parse(readFileSync(new URL('../fixtures/hex-grid.json', import.meta.url), 'utf8'));
const near = (actual, expected, within = 1e-5) => assert.ok(Math.abs(actual - expected) <= within, `${actual} is not ${expected}`);
const CELL = 50;
const token = (type, q, r, cells = 1, id = 'a') => {
  const { x, y } = hexCenter(type, { q, r }), place = hexPlace(type, cells, { x: x - cells / 2, y: y - cells / 2 + (cells % 2 ? 0 : .3) }, 40, 40);
  return { id, gridX: place.x, gridY: place.y, cells, elevation: 0 };
};
const middle = t => ({ x: t.gridX + t.cells / 2, y: t.gridY + t.cells / 2 });

test('tokens rest where the server puts them', () => {
  for (const [type, size, x, y, width, height, left, top] of cases.places) {
    const place = hexPlace(type, size, { x, y }, width, height);
    near(place.x, left); near(place.y, top);
    assert.deepEqual(hexPlace(type, size, place, width, height), place);
  }
  for (const [type, size, x, y, count] of cases.under) assert.equal(hexesUnder(type, size, { x, y }).length, count);
  assert.deepEqual(hexPlace('hex-vertical', 3, { x: 5, y: 5 }, 1, 1), { x: 0, y: 0 });
});

test('dragging snaps to a hexagon, and Alt keeps the free place', () => {
  const t = token('hex-vertical', 3, 3), free = position(t, { x: 20, y: 31 }, CELL, 2000, 2000, false, 'hex-vertical');
  near(free.gridX, t.gridX + .4); near(free.gridY, t.gridY + .62);
  const moved = position(t, { x: 20, y: 31 }, CELL, 2000, 2000, true, 'hex-vertical');
  assert.deepEqual(hexAt('hex-vertical', middle({ ...t, ...moved })), { q: 3, r: 4 });
});

test('arrow keys take one step, keep the line and stay on the grid', () => {
  for (const type of HEX_TYPES) for (const cells of [1, 2, 3]) {
    const start = token(type, 6, 8, cells), across = type === 'hex-vertical' ? 'gridX' : 'gridY';
    const straight = type === 'hex-vertical' ? { x: 0, y: 1 } : { x: 1, y: 0 };
    let t = start;
    for (let i = 1; i <= 8; i++) {
      const [next] = arrowStep([t], straight, CELL, 2000, 2000, type);
      near(Math.hypot(next.gridX - t.gridX, next.gridY - t.gridY), 1);
      near(Math.abs(next[across] - start[across]), i % 2 / 2);
      assert.deepEqual(hexPlace(type, cells, { x: next.gridX, y: next.gridY }, 40, 40), { x: next.gridX, y: next.gridY });
      t = next;
    }
    const seen = new Set();
    for (const x of [-1, 0, 1]) for (const y of [-1, 0, 1]) if (x || y) {
      const [next] = arrowStep([start], { x, y }, CELL, 2000, 2000, type);
      assert.equal(Math.round(hexLength(type, next.gridX - start.gridX, next.gridY - start.gridY)), 1);
      seen.add(`${next.gridX.toFixed(3)},${next.gridY.toFixed(3)}`);
    }
    assert.equal(seen.size, 6, 'the eight key combinations reach the six neighbors');
  }
  // At the border the other side is used, and a step out of the map is refused.
  const corner = token('hex-vertical', 9, 0);
  assert.deepEqual(hexAt('hex-vertical', middle(arrowStep([corner], { x: 0, y: 1 }, CELL, 500, 500, 'hex-vertical')[0])), { q: 8, r: 1 });
  assert.equal(arrowStep([corner], { x: 1, y: 0 }, CELL, 500, 500, 'hex-vertical'), undefined);
  // A group keeps its formation.
  const group = [token('hex-vertical', 2, 2), token('hex-vertical', 2, 3, 2, 'b')], moved = arrowStep(group, { x: 0, y: 1 }, CELL, 2000, 2000, 'hex-vertical');
  near(moved[1].gridX - moved[0].gridX, group[1].gridX - group[0].gridX); near(moved[1].gridY - moved[0].gridY, group[1].gridY - group[0].gridY);
  // Square scenes step as before.
  assert.deepEqual(arrowStep([{ id: 'a', gridX: 1, gridY: 1, cells: 1 }], { x: 1, y: 1 }, CELL, 500, 500), [{ id: 'a', gridX: 2, gridY: 2, cells: 1 }]);
});

test('routes count hexagons and go around walls by the shortest way', () => {
  for (const type of HEX_TYPES) {
    const from = [token(type, 2, 6)], to = [token(type, 7, 6)], total = route => routeMeasurements(route, 5, type).total;
    assert.equal(total([from, to]), 25);
    assert.equal(suggestTokenRoute([from, to], [], CELL, 1000, 1000, {}, type), undefined);
    // A wall across the line between both, from the border of the map to a gap.
    const a = middle(from[0]), b = middle(to[0]), cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2, dx = b.x - a.x, dy = b.y - a.y;
    const wall = { id: 'w', kind: 'wall', x1: (cx - dy * .7) * CELL, y1: (cy + dx * .7) * CELL, x2: (cx + dy * .7) * CELL, y2: (cy - dx * .7) * CELL };
    const found = suggestTokenRoute([from, to], [wall], CELL, 1000, 1000, { milliseconds: 1000 }, type);
    assert.ok(found?.length > 2);
    assert.deepEqual(found.at(-1), to);
    for (let i = 1; i < found.length; i++) assert.equal(movementBlocked(found[i - 1][0], found[i][0], [wall], CELL), false);
    // Independent breadth-first search over hexagons.
    const steps = [[1, 0], [0, 1], [-1, 1], [-1, 0], [0, -1], [1, -1]], place = (q, r) => { const c = hexCenter(type, { q, r }); return { ...from[0], gridX: c.x - .5, gridY: c.y - .5 }; };
    let ring = [[2, 6]], count = 0; const seen = new Set(['2,6']);
    while (!seen.has('7,6')) {
      count++; const next = [];
      for (const [q, r] of ring) for (const [dq, dr] of steps) {
        const there = place(q + dq, r + dr), id = `${q + dq},${r + dr}`;
        if (seen.has(id) || there.gridX < 0 || there.gridY < 0 || there.gridX > 19 || there.gridY > 19 || movementBlocked(place(q, r), there, [wall], CELL)) continue;
        seen.add(id); next.push([q + dq, r + dr]);
      }
      ring = next;
    }
    assert.equal(total(found), count * 5);
    // A final point off the grid is kept exactly.
    const loose = [{ ...to[0], gridX: to[0].gridX + .3, gridY: to[0].gridY + .2 }], exact = suggestTokenRoute([from, loose], [wall], CELL, 1000, 1000, { milliseconds: 1000 }, type);
    assert.deepEqual(exact.at(-1), loose);
    // An open map with two far ends stays within the search budget.
    const sealed = { id: 's', kind: 'wall', x1: 60 * CELL, y1: 0, x2: 60 * CELL, y2: 60 * CELL };
    const far = [[{ ...token(type, 1, 1), ...position(token(type, 1, 1), { x: 0, y: 30 * CELL }, CELL, 6000, 6000, true, type) }],
      [{ ...token(type, 1, 1), ...position(token(type, 1, 1), { x: 110 * CELL, y: 30 * CELL }, CELL, 6000, 6000, true, type) }]];
    assert.ok(suggestTokenRoute(far, [sealed], CELL, 6000, 6000, { milliseconds: 5000 }, type), 'a long detour is found');
  }
});

test('the ruler counts hexagons along a line and keeps areas geometric', () => {
  for (const type of HEX_TYPES) {
    const grid = { type, cell: CELL, x: 13, y: 27 }, at = (q, r) => { const c = hexCenter(type, { q, r }); return { x: 13 + c.x * CELL, y: 27 + c.y * CELL }; };
    const label = (from, ...to) => {
      let line = { id: 'l', kind: 'line', origin: from, length: 0, width: 0, direction: 0, angle: 60, points: [{ x: 0, y: 0 }] };
      for (const point of to) line = dragMeasure(line, point);
      return { text: summary(line, 5 / CELL, 'ft', grid), line };
    };
    assert.equal(label(at(1, 1), at(5, 3)).text, `${hexDistance({ q: 1, r: 1 }, { q: 5, r: 3 }) * 5} ft`);
    assert.equal(label(at(1, 1), at(5, 1), at(5, 4)).text, '35 ft');
    // Any point inside a hexagon counts as that hexagon.
    const loose = at(5, 3); loose.x += 12; loose.y -= 14;
    assert.equal(label(at(1, 1), loose).text, '30 ft');
    assert.equal(label(at(1, 1), { x: at(1, 1).x + 10, y: at(1, 1).y }).text, '0 ft');
    // A rotated line is measured where it is drawn.
    const { line } = label(at(6, 6), at(9, 6)), turned = { ...line, direction: 60 };
    assert.equal(summary(turned, 5 / CELL, 'ft', grid), '15 ft');
    near(exactLength(turned, grid) / CELL, 3);
    const circle = { ...line, kind: 'circle', points: undefined, length: 100 };
    assert.equal(summary(circle, 5 / CELL, 'ft', grid), summary(circle, 5 / CELL, 'ft'));
  }
  const shift = dragMeasure({ kind: 'cone', origin: { x: 0, y: 0 } }, { x: 100, y: 62 }, true, 30);
  assert.equal(shift.direction, 30);
});

test('walls and objects snap to the grid that is drawn', () => {
  for (const type of HEX_TYPES) {
    const grid = { type, cell: CELL, x: 13, y: 27 }, center = hexCenter(type, { q: 4, r: 2 }), corner = hexCorners(type)[2];
    const to = (x, y) => ({ x: 13 + x * CELL, y: 27 + y * CELL }), exact = to(center.x + corner.x, center.y + corner.y);
    const snapped = snap({ x: exact.x + 6, y: exact.y - 7 }, [], 5, grid);
    near(snapped.x, exact.x); near(snapped.y, exact.y);
    const middle = snapPoint(grid, { x: to(center.x, 0).x + 9, y: to(0, center.y).y - 8 });
    near(middle.x, to(center.x, 0).x); near(middle.y, to(0, center.y).y);
  }
  assert.deepEqual(snapPoint({ cell: 70, x: 20, y: -10 }, { x: 150, y: 145 }), { x: 160, y: 130 });
});

test('the brush outline covers its hexagons and nothing else', () => {
  const inside = (points, { x, y }) => {
    let found = false;
    for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
      const a = points[i], b = points[j];
      if ((a.y > y) !== (b.y > y) && x < (b.x - a.x) * (y - a.y) / (b.y - a.y) + a.x) found = !found;
    }
    return found;
  };
  for (const type of HEX_TYPES) {
    for (const rings of [0, 1, 2, 10]) {
      const hexes = hexesAround({ q: 12, r: -3 }, rings), outline = hexOutline(type, hexes), group = new Set(hexes.map(({ q, r }) => `${q},${r}`));
      assert.equal(outline.length, 6 * (2 * rings + 1));
      assert.ok(outline.length <= 128, 'one stroke accepts 128 points');
      const grown = growOutline(outline, .02);
      for (const hex of hexesAround({ q: 12, r: -3 }, rings + 1)) {
        assert.equal(inside(outline, hexCenter(type, hex)), group.has(`${hex.q},${hex.r}`));
        assert.equal(inside(grown, hexCenter(type, hex)), group.has(`${hex.q},${hex.r}`));
      }
      for (const point of outline) assert.ok(inside(grown, point), 'the grown outline contains the exact one');
    }
    for (const size of [2, 4]) {
      const t = token(type, 6, 6, size), under = hexesUnder(type, size, { x: t.gridX, y: t.gridY }), outline = hexOutline(type, under);
      for (const hex of under) assert.ok(inside(outline, hexCenter(type, hex)));
    }
  }
});
