/**
 * Regions and places of a map, as the GM edits them. On a square grid q is the column
 * and r the row.
 *
 * Cells are "q,r" keys here and runs [r, first q, last q] everywhere else
 * (gravewright/maps/hexcrawl.py).
 */
import { hexAt, hexCenter, hexCorners, hexesUnder, isHex, snapPoint, HEX_RADIUS } from '../hex-grid.js';

export const NEIGHBORS = [[1, 0], [0, 1], [-1, 1], [-1, 0], [0, -1], [1, -1]];
export const keyOf = ({ q, r }) => `${q},${r}`;
export const cellOf = key => { const at = key.indexOf(','); return { q: Number(key.slice(0, at)), r: Number(key.slice(at + 1)) }; };

export function* decode(runs) {
  for (const [r, first, last] of runs) for (let q = first; q <= last; q++) yield `${q},${r}`;
}

export function encode(keys) {
  const runs = [];
  for (const { q, r } of [...keys].map(cellOf).sort((a, b) => a.r - b.r || a.q - b.q)) {
    const last = runs.at(-1);
    if (last && last[0] === r && last[2] === q - 1) last[2] = q;
    else if (!last || last[0] !== r || last[2] !== q) runs.push([r, q, q]);
  }
  return runs;
}

/** The grid of a scene in map pixels. */
export function gridOf(map) {
  return { type: isHex(map.gridType) ? map.gridType : 'square', cell: map.gridSize * map.imageScale,
    x: (map.gridOffsetX || 0) * map.imageScale, y: (map.gridOffsetY || 0) * map.imageScale,
    width: map.width, height: map.height };
}

const local = (grid, point) => ({ x: (point.x - grid.x) / grid.cell, y: (point.y - grid.y) / grid.cell });
export const isSquare = grid => grid.type === 'square';
const cellAt = (type, { x, y }) => type === 'square' ? { q: Math.floor(x), r: Math.floor(y) } : hexAt(type, { x, y });
const CORNERS = [[-.5, -.5], [.5, -.5], [.5, .5], [-.5, .5]].map(([x, y]) => ({ x, y }));
export const cellUnder = (grid, point) => cellAt(grid.type, local(grid, point));
export function middle(grid, hex) {
  const center = isSquare(grid) ? { x: hex.q + .5, y: hex.r + .5 } : hexCenter(grid.type, hex);
  return { x: grid.x + center.x * grid.cell, y: grid.y + center.y * grid.cell };
}

/** Whether a cell touches the map, as the server decides it. */
export function inside(grid, hex) {
  const { x, y } = middle(grid, hex), flat = grid.type === 'hex-horizontal';
  const wide = (flat ? HEX_RADIUS : .5) * grid.cell, tall = (flat || isSquare(grid) ? .5 : HEX_RADIUS) * grid.cell;
  return x > -wide && x < grid.width + wide && y > -tall && y < grid.height + tall;
}

/** Cells covered by a brush whose center is at this place of the grid. */
function stampAt({ type }, place, size) {
  if (size === 1) return [cellAt(type, place)];
  const x = place.x - size / 2, y = place.y - size / 2;
  if (type !== 'square') return hexesUnder(type, size, { x, y });
  return Array.from({ length: size * size }, (_, index) => ({ q: Math.round(x) + index % size, r: Math.round(y) + Math.floor(index / size) }));
}
/** Where the brush rests: on a cell when its size is odd, on a corner when it is even. */
function rest(grid, point, size) {
  if (!isSquare(grid)) return local(grid, snapPoint(grid, point, size % 2 ? 'center' : 'corner'));
  const { x, y } = local(grid, point);
  return size % 2 ? { x: Math.floor(x) + .5, y: Math.floor(y) + .5 } : { x: Math.round(x), y: Math.round(y) };
}
/** Whole cells under a brush along a stroke, as keys. */
export function brush(grid, start, end, size) {
  const keys = new Set(), stamped = new Set();
  const steps = Math.max(1, Math.ceil(Math.hypot(end.x - start.x, end.y - start.y) / grid.cell / .2));
  for (let step = 0; step <= steps; step++) {
    const point = { x: start.x + (end.x - start.x) * step / steps, y: start.y + (end.y - start.y) * step / steps };
    const place = rest(grid, point, size);
    const stamp = `${place.x.toFixed(3)}:${place.y.toFixed(3)}`;
    if (stamped.has(stamp)) continue;
    stamped.add(stamp);
    for (const hex of stampAt(grid, place, size))
      if (inside(grid, hex)) keys.add(keyOf(hex));
  }
  return keys;
}

/** The border of a group of cells as an SVG path; holes and separate pieces are kept. */
export function outline(grid, keys) {
  const corners = isSquare(grid) ? CORNERS : hexCorners(grid.type), edges = new Map(), near = ([x, y]) => `${Math.round(x * 100)},${Math.round(y * 100)}`;
  for (const key of keys) {
    const center = middle(grid, cellOf(key)), points = corners.map(({ x, y }) => [center.x + x * grid.cell, center.y + y * grid.cell]);
    points.forEach((point, index) => {
      const next = points[(index + 1) % points.length];
      // An edge drawn both ways lies between two cells of the group.
      if (!edges.delete(`${near(next)} ${near(point)}`)) edges.set(`${near(point)} ${near(next)}`, [point, next]);
    });
  }
  // Squares that touch by a corner leave two lines starting there.
  const from = new Map(), path = [];
  for (const edge of edges.values()) { const key = near(edge[0]); if (from.has(key)) from.get(key).push(edge); else from.set(key, [edge]); }
  for (const [start, waiting] of from) while (waiting.length) {
    const ring = [];
    for (let key = start, edge; (edge = from.get(key)?.pop()); key = near(edge[1])) ring.push(edge[0]);
    path.push('M' + ring.map(([x, y]) => `${Math.round(x * 100) / 100} ${Math.round(y * 100) / 100}`).join('L') + 'Z');
  }
  return path.join('');
}

/** The cell of a region closest to its middle, where its name goes. */
export function heart(grid, keys) {
  let x = 0, y = 0, count = 0, best, distance = Infinity;
  for (const key of keys) { const point = middle(grid, cellOf(key)); x += point.x; y += point.y; count++; }
  for (const key of keys) {
    const point = middle(grid, cellOf(key)), away = Math.hypot(point.x - x / count, point.y - y / count);
    if (away < distance) { best = point; distance = away; }
  }
  return best;
}

/** The part of a point of interest that is saved. */
export const pointValues = ({ id, name, sceneId, journalId, pageId, shown = false }) => ({ id, name, sceneId, journalId, pageId, shown });

export function createHexState(value) {
  const regionAt = new Map();
  const regions = new Map(value.regions.map(row => [row.id, { ...row, keys: new Set(decode(row.cells)) }]));
  for (const region of regions.values()) for (const key of region.keys) regionAt.set(key, region.id);
  return { version: value.version, regions, regionAt, tables: value.tables,
    places: new Map(value.places.map(row => [keyOf(row), row])) };
}
