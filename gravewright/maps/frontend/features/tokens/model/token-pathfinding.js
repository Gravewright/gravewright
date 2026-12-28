import { HEX_ROW, hexLength, isHex } from '../../../../static/gravewright_maps/hex-grid.js';
import { movementBlocked } from './token-interaction.js';
import { routeMeasurements } from './token-route.js';
const SQUARE_STEPS = [-1, 0, 1].flatMap(x => [-1, 0, 1].map(y => [x, y])).filter(([x, y]) => x || y);
const HEX_STEPS = [[1, 0], [-1, 0], [.5, HEX_ROW], [-.5, HEX_ROW], [.5, -HEX_ROW], [-.5, -HEX_ROW]];
/** Neighboring cells and the cost of a displacement on each grid. */
const movement = type => !isHex(type) ? { steps: SQUARE_STEPS, reach: Math.SQRT2, cost: Math.hypot }
    : { steps: type === 'hex-vertical' ? HEX_STEPS : HEX_STEPS.map(([x, y]) => [y, x]), reach: 1 + 1e-4, cost: (x, y) => hexLength(type, x, y) };
/** A bounded A* search; exact existing movement tests remain authoritative for every edge. */
export function suggestTokenRoute(route, walls, cell, width, height, limits = {}, type = 'square') {
    if (route.length < 2 || !(cell > 0) || !Number.isFinite(width + height + cell))
        return;
    const first = route[0], last = route.at(-1);
    if (!first.length || first.length !== last.length)
        return;
    const anchor = first[0], dx = last[0].gridX - anchor.gridX, dy = last[0].gridY - anchor.gridY;
    // A formation that was independently clamped against map edges cannot share a translation path.
    if (first.some((t, i) => t.id !== last[i].id || Math.abs(last[i].gridX - t.gridX - dx) > 1e-7 || Math.abs(last[i].gridY - t.gridY - dy) > 1e-7))
        return;
    const rows = (x, y) => first.map(t => ({ ...t, gridX: t.gridX + x, gridY: t.gridY + y }));
    const inside = (x, y) => first.every(t => t.gridX + x >= 0 && t.gridY + y >= 0 &&
        t.gridX + x + t.cells <= width / cell && t.gridY + y + (t.heightCells ?? t.cells) <= height / cell);
    if (!inside(0, 0) || !inside(dx, dy))
        return;
    const clear = (x, y, nx, ny) => first.every(t => !movementBlocked({ ...t, gridX: t.gridX + x, gridY: t.gridY + y }, { gridX: t.gridX + nx, gridY: t.gridY + ny }, walls, cell));
    const chosenBlocked = route.slice(1).some((step, i) => step.some((token, j) =>
        movementBlocked(route[i][j], token, walls, cell)));
    // A valid detour is useful even when the drawn straight line cuts through a wall.
    const shorter = (candidate) => candidate.length <= 512 &&
        (chosenBlocked || routeMeasurements(candidate, 1, type).total + 1e-6 < routeMeasurements(route, 1, type).total) ? candidate : undefined;
    if (clear(0, 0, dx, dy))
        return shorter([first, last]);
    const heap = [];
    const push = (node) => {
        let i = heap.length;
        heap.push(node);
        while (i) {
            const p = (i - 1) >> 1;
            if (heap[p].f <= node.f)
                break;
            heap[i] = heap[p];
            i = p;
        }
        heap[i] = node;
    };
    const pop = () => {
        const result = heap[0], tail = heap.pop();
        if (heap.length) {
            let i = 0;
            while (i * 2 + 1 < heap.length) {
                let child = i * 2 + 1;
                if (child + 1 < heap.length && heap[child + 1].f < heap[child].f)
                    child++;
                if (heap[child].f >= tail.f)
                    break;
                heap[i] = heap[child];
                i = child;
            }
            heap[i] = tail;
        }
        return result;
    };
    const hex = isHex(type), { steps, reach, cost } = movement(type);
    // Rows of hexagons lie on fractions of a cell; sums of them must still meet.
    const key = hex ? (x, y) => `${Math.round(x * 1e4)},${Math.round(y * 1e4)}` : (x, y) => `${x},${y}`;
    const goal = key(dx, dy), arrived = hex ? node => key(node.x, node.y) === goal : node => node.x === dx && node.y === dy;
    // Many hexagonal routes have the same length: look first at the ones closer to the end.
    const ahead = (x, y) => cost(dx - x, dy - y) * (hex ? 1.0001 : 1);
    const best = new Map([[key(0, 0), 0]]);
    const deadline = performance.now() + (limits.milliseconds ?? 100);
    const budget = limits.nodes ?? 12000;
    push({ x: 0, y: 0, g: 0, f: ahead(0, 0) });
    let explored = 0;
    while (heap.length && explored++ < budget) {
        if (performance.now() > deadline)
            return;
        const current = pop();
        if (current.g !== best.get(key(current.x, current.y)))
            continue;
        if (arrived(current)) {
            const points = [];
            for (let n = current; n; n = n.parent)
                points.push(n);
            points.reverse();
            // Collapse only collinear edges: never introduce untested shortcuts through walls.
            const compact = [points[0]];
            for (let i = 1; i < points.length - 1; i++) {
                const a = compact.at(-1), b = points[i], c = points[i + 1];
                if (Math.abs((b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x)) > 1e-8)
                    compact.push(b);
            }
            compact.push(current);
            return shorter(compact.map(n => rows(n.x, n.y)));
        }
        const neighbors = steps.map(([x, y]) => [current.x + x, current.y + y]).filter(([x, y]) => !hex || key(x, y) !== goal);
        // Exact final click can be fractional (Alt/no snapping); do not round it away.
        if (Math.hypot(current.x - dx, current.y - dy) <= reach)
            neighbors.push([dx, dy]);
        for (const [x, y] of neighbors) {
            const g = current.g + cost(x - current.x, y - current.y), id = key(x, y);
            if (g >= (best.get(id) ?? Infinity) || !inside(x, y) || !clear(current.x, current.y, x, y))
                continue;
            best.set(id, g);
            push({ x, y, g, f: g + ahead(x, y), parent: current });
        }
    }
}
