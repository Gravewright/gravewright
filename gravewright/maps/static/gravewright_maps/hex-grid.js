/**
 * Hexagonal grid geometry. gravewright/maps/hexgrid.py must give the same answers
 * for tests/fixtures/hex-grid.json.
 *
 * Lengths are in cells: one cell is the distance between the centers of two
 * neighboring hexagons, which is also the width of a hexagon between flat sides.
 * Hexagons use axial coordinates {q, r}. Positions start at the grid origin, the
 * top left corner of the box around hexagon {0, 0}.
 *
 * Vertical hexagons point up and form rows; horizontal ones have a flat side up and
 * form columns. Each orientation is the other with its axes exchanged, so only the
 * vertical one is written out.
 */
export const HEX_TYPES = Object.freeze(['hex-vertical', 'hex-horizontal']);
export const GRID_TYPES = Object.freeze(['square', ...HEX_TYPES]);
export const isHex = type => HEX_TYPES.includes(type);
/** From the center to a corner, and between two rows of vertical hexagons. */
export const HEX_RADIUS = 1 / Math.sqrt(3), HEX_ROW = Math.sqrt(3) / 2;

const flat = type => type === 'hex-horizontal';
const zero = value => value || 0;

export function hexCenter(type, { q, r }) {
  if (flat(type)) { const { x, y } = hexCenter('hex-vertical', { q: r, r: q }); return { x: y, y: x }; }
  return { x: .5 + q + r / 2, y: HEX_RADIUS + r * HEX_ROW };
}

/** The hexagon that contains a point. */
export function hexAt(type, { x, y }) {
  if (flat(type)) { const { q, r } = hexAt('hex-vertical', { x: y, y: x }); return { q: r, r: q }; }
  const row = (y - HEX_RADIUS) / HEX_ROW, column = x - .5 - row / 2, third = -row - column;
  let q = Math.floor(column + .5), r = Math.floor(row + .5);
  const s = Math.floor(third + .5), dq = Math.abs(q - column), dr = Math.abs(r - row), ds = Math.abs(s - third);
  // The three rounded coordinates must add up to zero; the least certain one gives way.
  if (dq > dr && dq > ds) q = -r - s;
  else if (dr > ds) r = -q - s;
  return { q: zero(q), r: zero(r) };
}

/** Steps between two hexagons. */
export function hexDistance(a, b) {
  const q = a.q - b.q, r = a.r - b.r;
  return (Math.abs(q) + Math.abs(r) + Math.abs(q + r)) / 2;
}

/** Add the part of a segment inside the box, joined to the current line when they touch. */
function clip(lines, open, ax, ay, bx, by, width, height) {
  let from = 0, to = 1;
  const dx = bx - ax, dy = by - ay;
  for (const [step, room] of [[-dx, ax], [dx, width - ax], [-dy, ay], [dy, height - ay]]) {
    if (!step) { if (room < 0) return false; continue; }
    const t = room / step;
    if (step < 0) from = Math.max(from, t); else to = Math.min(to, t);
    if (from >= to) return false;
  }
  if (open && !from) lines.at(-1).push(ax + dx * to, ay + dy * to);
  else lines.push([ax + dx * from, ay + dy * from, ax + dx * to, ay + dy * to]);
  return to === 1;
}

/** How many hexagons cover a map, to refuse a grid too dense to read. */
export function hexCount({ cellSize, width, height }) {
  return width * height / (cellSize * cellSize * HEX_ROW);
}

/**
 * Lines of the grid inside a map, in pixels: arrays of x, y, x, y… Each edge appears
 * once, so a translucent grid has an even color.
 */
export function hexLines({ type, cellSize, offsetX = 0, offsetY = 0, width, height }) {
  if (flat(type)) return hexLines({ type: 'hex-vertical', cellSize, offsetX: offsetY, offsetY: offsetX,
    width: height, height: width }).map(line => line.map((_, index) => line[index ^ 1]));
  const lines = [], radius = HEX_RADIUS * cellSize, step = HEX_ROW * cellSize;
  const first = Math.floor(-offsetY / step) - 1, last = Math.ceil((height - offsetY) / step);
  for (let row = first; row <= last; row++) {
    const middle = offsetY + radius + row * step, shoulder = middle - radius / 2;
    // The left corner of the first hexagon that can reach the map.
    const shift = offsetX + (row & 1) * cellSize / 2;
    const left = shift + (Math.floor(-shift / cellSize) - 1) * cellSize, count = Math.ceil((width - left) / cellSize) + 1;
    let open = false;
    for (let half = 0; half < count * 2; half++) {
      const top = half % 2;
      open = clip(lines, open, left + half * cellSize / 2, top ? middle - radius : shoulder,
        left + (half + 1) * cellSize / 2, top ? shoulder : middle - radius, width, height);
    }
    for (let column = 0; column < count; column++)
      clip(lines, false, left + column * cellSize, shoulder, left + column * cellSize, shoulder + radius, width, height);
  }
  return lines;
}

/** Hexagons crossed by a straight displacement; whole for a move between equal places. */
export function hexLength(type, x, y) {
  if (flat(type)) return hexLength('hex-vertical', y, x);
  const r = y / HEX_ROW, q = x - r / 2;
  return Math.max(Math.abs(q), Math.abs(r), Math.abs(q + r));
}

/** Corners from the center, clockwise on the screen. */
export function hexCorners(type) {
  // Exchanging the axes reverses the direction.
  if (flat(type)) return hexCorners('hex-vertical').map(({ x, y }) => ({ x: y, y: x })).reverse();
  const side = HEX_RADIUS / 2;
  return [[0, -HEX_RADIUS], [.5, -side], [.5, side], [0, HEX_RADIUS], [-.5, side], [-.5, -side]].map(([x, y]) => ({ x, y }));
}

const nearest = (point, places) => places.reduce((best, place) =>
  Math.hypot(place.x - point.x, place.y - point.y) < Math.hypot(best.x - point.x, best.y - point.y) ? place : best);
const cornersAt = (type, hex) => {
  const center = hexCenter(type, hex);
  return hexCorners(type).map(corner => ({ x: center.x + corner.x, y: center.y + corner.y }));
};

/** The closest place of a grid to a point of the map: a hexagon center or corner, or a square corner. */
export function snapPoint({ type, cell, x = 0, y = 0 }, point, to = 'center') {
  const local = { x: (point.x - x) / cell, y: (point.y - y) / cell }, hex = isHex(type) && hexAt(type, local);
  const place = !hex ? { x: Math.round(local.x), y: Math.round(local.y) }
    : to === 'corner' ? nearest(local, cornersAt(type, hex)) : hexCenter(type, hex);
  return { x: x + place.x * cell, y: y + place.y * cell };
}

/** Both ends of a corner shared by three hexagons must give the same number. */
const settle = value => Math.round(value * 1e6) / 1e6;

/**
 * Where a token rests: odd sizes on the center of a hexagon, even sizes where three
 * hexagons meet. Takes and returns its top left corner, kept inside the map.
 */
export function hexPlace(type, size, { x, y }, width, height) {
  const room = { x: Math.max(0, width - size), y: Math.max(0, height - size) }, half = size / 2;
  const free = { x: Math.min(room.x, Math.max(0, x)), y: Math.min(room.y, Math.max(0, y)) };
  const middle = hexAt(type, { x: free.x + half, y: free.y + half }), even = Math.floor(size + .5) % 2 === 0;
  let best, distance = Infinity;
  for (let q = -2; q <= 2; q++) for (let r = -2; r <= 2; r++) {
    const hex = { q: middle.q + q, r: middle.r + r };
    for (const place of even ? cornersAt(type, hex) : [hexCenter(type, hex)]) {
      const left = settle(place.x - half), top = settle(place.y - half), away = Math.hypot(left - free.x, top - free.y);
      if (left < 0 || top < 0 || left > room.x || top > room.y || away >= distance - 1e-6) continue;
      best = { x: left, y: top }; distance = away;
    }
  }
  return best ?? free;
}

/**
 * One step in the direction of the arrow keys, best choice first. The axis without a
 * straight neighbor alternates sides, so holding the key keeps the token on its line.
 */
export function hexSteps(type, center, { x, y }) {
  if (flat(type)) return hexSteps('hex-vertical', { x: center.y, y: center.x }, { x: y, y: x }).map(step => ({ x: step.y, y: step.x }));
  if (!x && !y) return [];
  if (!y) return [{ x, y: 0 }];
  if (x) return [{ x: x / 2, y: y * HEX_ROW }];
  const side = Math.floor((center.y - HEX_RADIUS) / HEX_ROW + .5) & 1 ? -.5 : .5;
  return [{ x: side, y: y * HEX_ROW }, { x: -side, y: y * HEX_ROW }];
}

/** A hexagon and the given number of rings around it. */
export function hexesAround({ q, r }, rings = 0) {
  const hexes = [];
  for (let a = -rings; a <= rings; a++) for (let b = Math.max(-rings, -a - rings); b <= Math.min(rings, rings - a); b++) hexes.push({ q: q + a, r: r + b });
  return hexes;
}

/** Hexagons under a token given by its top left corner. */
export function hexesUnder(type, size, { x, y }) {
  const center = { x: x + size / 2, y: y + size / 2 }, middle = hexAt(type, center);
  return hexesAround(middle, Math.ceil(size / 2 / HEX_ROW) + 1).filter(hex => {
    const { x: left, y: top } = hexCenter(type, hex);
    return hex.q === middle.q && hex.r === middle.r || Math.hypot(left - center.x, top - center.y) < size / 2 - 1e-6;
  });
}

/** Outline of a group of joined hexagons, as one closed polygon. */
export function hexOutline(type, hexes) {
  const key = ({ x, y }) => `${Math.round(x * 1e4)},${Math.round(y * 1e4)}`, edges = new Map();
  for (const hex of hexes) {
    const corners = cornersAt(type, hex);
    corners.forEach((corner, index) => {
      const next = corners[(index + 1) % 6];
      // An edge drawn both ways lies between two hexagons of the group.
      if (!edges.delete(`${key(next)} ${key(corner)}`)) edges.set(`${key(corner)} ${key(next)}`, [corner, next]);
    });
  }
  const from = new Map([...edges.values()].map(([corner, next]) => [key(corner), [corner, next]])), points = [];
  for (let [corner, next] = from.values().next().value; points.length < from.size; [corner, next] = from.get(key(next))) points.push(corner);
  return points;
}

/** Move the sides of a clockwise outline outward, so neighboring groups overlap a little. */
export function growOutline(points, distance) {
  const normal = (a, b) => { const length = Math.hypot(b.x - a.x, b.y - a.y); return { x: (b.y - a.y) / length, y: (a.x - b.x) / length }; };
  return points.map((point, index) => {
    const before = normal(points.at(index - 1), point), after = normal(point, points[(index + 1) % points.length]);
    const scale = distance / (1 + before.x * after.x + before.y * after.y);
    return { x: point.x + (before.x + after.x) * scale, y: point.y + (before.y + after.y) * scale };
  });
}
