/** Routes of the party over the cells of a map, and what they take (gravewright/maps/travel.py). */
import { cellOf, decode, isSquare, keyOf, middle, NEIGHBORS } from './model.js';

const AROUND = [[1, 0], [0, 1], [-1, 0], [0, -1], [1, 1], [-1, 1], [-1, -1], [1, -1]];
export const MAX_ROUTE = 500;
const SLACK = 1e-6;

/** The costs of cells other than one, as the server sends them; zero cannot be crossed. */
export function readCosts(groups) {
  const costs = new Map();
  for (const { cost, cells } of groups) for (const key of decode(cells)) costs.set(key, cost);
  return costs;
}

/** Steps between two cells; on squares a diagonal is one step. */
export function steps(grid, a, b) {
  const q = Math.abs(a.q - b.q), r = Math.abs(a.r - b.r);
  return isSquare(grid) ? Math.max(q, r) : (q + r + Math.abs(a.q - b.q + a.r - b.r)) / 2;
}

function heap() {
  const rows = [];
  return {
    get size() { return rows.length; },
    push(rank, key) {
      let at = rows.push([rank, key]) - 1;
      for (let up; at && rows[up = (at - 1) >> 1][0] > rows[at][0]; at = up) [rows[up], rows[at]] = [rows[at], rows[up]];
    },
    pop() {
      const first = rows[0], last = rows.pop();
      if (rows.length) {
        rows[0] = last;
        for (let at = 0, next; ; at = next) {
          next = 2 * at + 1;
          if (next + 1 < rows.length && rows[next + 1][0] < rows[next][0]) next++;
          if (next >= rows.length || rows[next][0] >= rows[at][0]) break;
          [rows[next], rows[at]] = [rows[at], rows[next]];
        }
      }
      return first[1];
    },
  };
}

/** The cheapest way between two cells, both included; ``undefined`` when there is none.
 * Among equal ways the one closest to a straight line wins. */
export function findRoute(grid, costs, inside, from, to) {
  const goal = keyOf(to), start = keyOf(from), least = Math.min(1, ...[...new Set(costs.values())].filter(Boolean));
  if (costs.get(goal) === 0 || !inside(to)) return undefined;
  const a = middle(grid, from), b = middle(grid, to), length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
  const spent = new Map([[start, 0]]), before = new Map(), done = new Set(), open = heap();
  const aside = cell => { const p = middle(grid, cell); return Math.abs((p.x - a.x) * (b.y - a.y) - (p.y - a.y) * (b.x - a.x)) / length / grid.cell * 1e-3 * least; };
  open.push(0, start);
  while (open.size) {
    const key = open.pop();
    if (key === goal) {
      const route = [];
      for (let at = goal; at; at = before.get(at)) route.unshift(cellOf(at));
      return route;
    }
    if (done.has(key)) continue;
    done.add(key);
    const { q, r } = cellOf(key);
    for (const [dq, dr] of isSquare(grid) ? AROUND : NEIGHBORS) {
      const next = { q: q + dq, r: r + dr }, name = keyOf(next), cost = costs.get(name) ?? 1;
      if (cost === 0 || done.has(name) || !inside(next)) continue;
      const total = spent.get(key) + cost + aside(next);
      if (total >= (spent.get(name) ?? Infinity)) continue;
      spent.set(name, total); before.set(name, key);
      open.push(total + steps(grid, next, to) * least, name);
    }
  }
  return undefined;
}

/** What a route takes: cells entered, movement, days, how many cells are unknown, and the
 * places in it where a travel turn ends. ``turn`` is the part of a turn already gone. */
export function measure(route, costs, { pace, turns, known, turn = 0 }) {
  let cost = 0, unknown = 0;
  const ends = [];
  route.slice(1).forEach((cell, index) => {
    const key = keyOf(cell), before = Math.floor(turn + cost / pace + SLACK);
    cost += costs.get(key) ?? 1;
    if (known && !known.has(key)) unknown++;
    if (Math.floor(turn + cost / pace + SLACK) > before) ends.push(index + 1);
  });
  return { cells: route.length - 1, cost, days: cost / pace / turns, unknown, ends };
}

export const rounded = value => Math.round(value * 100) / 100;
