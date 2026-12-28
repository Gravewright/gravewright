/**
 * Hexagonal cells of a Map Builder project. A painted hexagon is an ordinary
 * floor whose shape is that hexagon, so saving, rendering and scene generation
 * need no other format.
 *
 * Cells are {x, y} pairs holding the axial q and r. Lengths are in project cells;
 * an imported scene can have its own grid size and origin inside the project.
 */
import { isHex, hexAt, hexCenter, hexCorners, hexesUnder, growOutline, snapPoint, HEX_ROW } from '../hex-grid.js';
import { documentBounds } from './document-bounds.js';
import { visibleBounds } from './wall-art.js';
import { clipFloorRing, floorContainsPoint, floorShapeFromRings, floorShapeLimits, floorShapeRings } from './floor-geometry.js';

/** Painted hexagons overlap a little, so no line of background shows between them. */
const OVERLAP = .015;
/** A smaller remainder at the edge of the map is already covered by its neighbors. */
const SLIVER = .02;
const NEIGHBORS = [[1, 0], [0, 1], [-1, 1], [-1, 0], [0, -1], [1, -1]];
const keyOf = ({ x, y }) => `${x}:${y}`;
const pairs = points => points.map(({ x, y }) => [x, y]);

/** The hexagonal grid of a project in project cells, or null for a square grid. */
export function hexGrid(document) {
    if (!isHex(document?.gridType)) return null;
    const geometry = document.sceneGeometry, scale = (geometry?.imageScale ?? 1) / document.cellSize;
    return { type: document.gridType, cell: geometry ? geometry.gridSize * scale : 1,
        x: (geometry?.gridOffsetX || 0) * scale, y: (geometry?.gridOffsetY || 0) * scale };
}

/** Snap to the closest hexagon center, corner, or either of them, inside the map. */
export function snapToHex(document, point, to = 'any') {
    const grid = hexGrid(document), bounds = documentBounds(document);
    const places = (to === 'any' ? ['center', 'corner'] : [to]).map(kind => snapPoint(grid, point, kind));
    const away = place => Math.hypot(place.x - point.x, place.y - point.y);
    const place = places.reduce((best, next) => away(next) < away(best) ? next : best);
    return { x: Math.max(0, Math.min(bounds.width, place.x)), y: Math.max(0, Math.min(bounds.height, place.y)) };
}

/** One period of the grid lines, for a grid with cells of the given size. */
export function hexPattern(type, size = 1) {
    const across = type === 'hex-horizontal', row = 2 * HEX_ROW, side = Math.tan(Math.PI / 6) / 2;
    const line = points => 'M' + points.map(([x, y]) => (across ? [y, x] : [x, y]).map(value => value * size).join(' ')).join('L');
    // Lines on the border of the pattern are drawn on both sides, each showing half of its width.
    const path = [[[0, side], [.5, 0], [1, side]], [[0, side], [0, HEX_ROW]], [[1, side], [1, HEX_ROW]],
        [[0, HEX_ROW], [.5, HEX_ROW + side], [1, HEX_ROW]], [[.5, HEX_ROW + side], [.5, row]]].map(line).join('');
    return { width: (across ? row : 1) * size, height: (across ? 1 : row) * size, path };
}

/**
 * The drawn part of an image cut out as one tile, or null for a texture that fills
 * its rectangle. Tiles are recognized by four empty corners.
 * `builder_render._tile_bounds` must give the same answer for generated scenes.
 */
export function tileArtBounds(pixels, width, height) {
    const bounds = visibleBounds(pixels, width, height, 128);
    if (!bounds) return null;
    const empty = (u, v) => pixels[((bounds.y + Math.floor(bounds.height * v)) * width + bounds.x + Math.floor(bounds.width * u)) * 4 + 3] < 128;
    return [1 / 12, 11 / 12].every(u => [1 / 12, 11 / 12].every(v => empty(u, v))) ? bounds : null;
}

/** Size of a tile image over a hexagon: hexagonal art fills it, other shapes keep their proportions. */
export function tileArtSize(type, width, height) {
    const box = type === 'hex-horizontal' ? [2 / Math.sqrt(3), 1] : [1, 2 / Math.sqrt(3)];
    const scale = [box[0] / width, box[1] / height], even = Math.min(...scale);
    // A little larger than the hexagon, so the soft edge of the art leaves no line between tiles.
    return scale.map((value, axis) => [width, height][axis] * (Math.max(...scale) / even <= 1.15 ? value : even) * 1.02);
}

/** One period of a texture that puts a tile image on every hexagon, in project cells. */
export function hexTexture(grid, bounds, rotation = 0) {
    const { type, cell } = grid, across = type === 'hex-horizontal', turned = rotation % 180 !== 0;
    const size = tileArtSize(type, ...(turned ? [bounds.height, bounds.width] : [bounds.width, bounds.height]));
    const [width, height] = across ? [2 * HEX_ROW, 1] : [1, 2 * HEX_ROW], images = [];
    for (const lines of [-2, 0, 2]) for (const steps of [-1, 0, 1]) for (const line of [0, 1]) {
        const [q, r] = across ? [lines + line, steps - lines / 2] : [steps - lines / 2, lines + line];
        const center = hexCenter(type, { q, r });
        if (center.x + size[0] / 2 <= 0 || center.y + size[1] / 2 <= 0 || center.x - size[0] / 2 >= width || center.y - size[1] / 2 >= height) continue;
        images.push({ x: center.x * cell, y: center.y * cell });
    }
    const [w, h] = turned ? [size[1], size[0]] : size;
    return { x: grid.x, y: grid.y, width: width * cell, height: height * cell, images, imageWidth: w * cell, imageHeight: h * cell };
}

export function createHexTiles(document) {
    const grid = hexGrid(document);
    if (!grid) return null;
    const bounds = documentBounds(document), box = { x: 0, y: 0, ...bounds }, { type, cell } = grid;
    const corners = hexCorners(type), grown = growOutline(corners, OVERLAP), known = new Map(), painted = new WeakMap();
    const local = point => ({ x: (point.x - grid.x) / cell, y: (point.y - grid.y) / cell });
    const at = point => { const { q, r } = hexAt(type, local(point)); return { x: q, y: r }; };
    const middle = ({ x, y }) => {
        const center = hexCenter(type, { q: x, r: y });
        return { x: grid.x + center.x * cell, y: grid.y + center.y * cell };
    };
    const ring = (center, outline) => outline.map(({ x, y }) => [center.x + x * cell, center.y + y * cell]);
    /** The visible part of a hexagon, or null outside the map. */
    function tile(value) {
        const key = keyOf(value);
        if (known.has(key)) return known.get(key);
        const center = middle(value), whole = ring(center, corners), visible = clipFloorRing(whole, box);
        let result = null;
        if (visible.length) {
            const xs = visible.map(point => point[0]), ys = visible.map(point => point[1]);
            if (Math.max(...xs) - Math.min(...xs) >= SLIVER && Math.max(...ys) - Math.min(...ys) >= SLIVER) {
                const inside = center.x >= 0 && center.y >= 0 && center.x < bounds.width && center.y < bounds.height;
                result = { cell: { x: value.x, y: value.y }, ring: visible, whole: ring(center, grown),
                    // Hexagons cut by the edge of the map are read inside their visible part.
                    sample: inside ? center : { x: xs.reduce((sum, x) => sum + x, 0) / xs.length, y: ys.reduce((sum, y) => sum + y, 0) / ys.length } };
            }
        }
        known.set(key, result);
        return result;
    }
    const outline = found => found.outline ??= clipFloorRing(found.whole, box);
    /** Every hexagon that can show inside a box, line by line. */
    function* within(left, top, right, bottom) {
        const across = type === 'hex-horizontal', a = local({ x: left, y: top }), b = local({ x: right, y: bottom });
        const [low, high, first, last] = across ? [a.y, b.y, a.x, b.x] : [a.x, b.x, a.y, b.y];
        for (let line = Math.floor(first / HEX_ROW) - 2; line <= Math.ceil(last / HEX_ROW) + 1; line++) {
            for (let step = Math.floor(low - line / 2) - 1; step <= Math.ceil(high - line / 2) + 1; step++) {
                const found = tile(across ? { x: line, y: step } : { x: step, y: line });
                if (found) yield found;
            }
        }
    }
    const everything = () => within(0, 0, bounds.width, bounds.height);
    const where = accept => [...everything()].filter(({ sample }) => accept(sample)).map(found => found.cell);
    const started = (cells, point) => {
        const first = at(point);
        return tile(first) && !cells.some(value => keyOf(value) === keyOf(first)) ? [first, ...cells] : cells;
    };

    /** Whole hexagons under a round brush, along the whole stroke. */
    function brush(start, end = start, size = 1) {
        const cells = new Map(), stamped = new Set();
        size = Math.max(1, Math.min(200, Math.floor(size)));
        const steps = Math.max(1, Math.ceil(Math.hypot(end.x - start.x, end.y - start.y) / cell / .2));
        for (let step = 0; step <= steps; step++) {
            const point = { x: start.x + (end.x - start.x) * step / steps, y: start.y + (end.y - start.y) * step / steps };
            const place = local(snapPoint(grid, point, size % 2 ? 'center' : 'corner'));
            const stamp = `${place.x.toFixed(3)}:${place.y.toFixed(3)}`;
            if (stamped.has(stamp)) continue;
            stamped.add(stamp);
            for (const { q, r } of size === 1 ? [hexAt(type, place)] : hexesUnder(type, size, { x: place.x - size / 2, y: place.y - size / 2 })) {
                const value = { x: q, y: r };
                if (tile(value)) cells.set(keyOf(value), value);
            }
        }
        return [...cells.values()];
    }
    const rectangle = (start, end = start) => started(where(({ x, y }) => x >= Math.min(start.x, end.x) && x <= Math.max(start.x, end.x)
        && y >= Math.min(start.y, end.y) && y <= Math.max(start.y, end.y)), start);
    const circle = (start, end = start) => {
        const radius = Math.hypot(end.x - start.x, end.y - start.y);
        return started(where(({ x, y }) => Math.hypot(x - start.x, y - start.y) <= radius), start);
    };
    const polygon = contains => where(({ x, y }) => contains(x, y));

    /** The hexagon a floor was painted as, or null for any other floor. */
    function read(item) {
        if (!painted.has(item)) painted.set(item, recognize(item));
        return painted.get(item);
    }
    function recognize(item) {
        if (!item.shape || item.brush || item.shape.cuts?.length || item.shape.contours.length !== 1
            || item.width > cell * 1.3 || item.height > cell * 1.3) return null;
        const points = floorShapeRings(item)[0];
        const found = tile(at({ x: points.reduce((sum, point) => sum + point[0], 0) / points.length,
            y: points.reduce((sum, point) => sum + point[1], 0) / points.length }));
        if (!found) return null;
        const expected = outline(found);
        return points.length === expected.length && points.every(point =>
            expected.some(([x, y]) => Math.abs(x - point[0]) < 1e-3 && Math.abs(y - point[1]) < 1e-3)) ? found.cell : null;
    }
    const geometry = value => floorShapeFromRings([outline(tile(value))]);

    /** Boundaries of a group, or null when one of them surrounds a hole. */
    function loop(group, distance) {
        const near = ([x, y]) => `${Math.round(x * 1e4)},${Math.round(y * 1e4)}`, edges = new Map();
        for (const value of group) {
            const points = ring(middle(value), corners);
            points.forEach((point, index) => {
                const next = points[(index + 1) % 6];
                // An edge drawn both ways lies between two hexagons of the group.
                if (!edges.delete(`${near(next)} ${near(point)}`)) edges.set(`${near(point)} ${near(next)}`, [point, next]);
            });
        }
        const from = new Map([...edges.values()].map(([point, next]) => [near(point), next])), points = [];
        const first = edges.values().next().value[0];
        let point = first;
        do { points.push({ x: point[0], y: point[1] }); point = from.get(near(point)); } while (near(point) !== near(first));
        if (points.length !== edges.size || points.length > floorShapeLimits.vertices - 4) return null;
        return pairs(distance ? growOutline(points, distance * cell) : points);
    }
    /**
     * Few polygons covering a set of hexagons. A group with a hole, or too large for
     * one polygon, is divided until every piece fits.
     */
    function contours(cells, overlap = false) {
        const rings = [], pending = [[...new Map(cells.map(value => [keyOf(value), value])).values()]];
        while (pending.length) {
            const rest = new Map(pending.pop().map(value => [keyOf(value), value]));
            while (rest.size) {
                const queue = [rest.values().next().value];
                rest.delete(keyOf(queue[0]));
                for (let index = 0; index < queue.length; index++) for (const [x, y] of NEIGHBORS) {
                    const key = keyOf({ x: queue[index].x + x, y: queue[index].y + y }), next = rest.get(key);
                    if (next) { queue.push(next); rest.delete(key); }
                }
                const outer = loop(queue, overlap ? OVERLAP : 0);
                if (outer) { const visible = clipFloorRing(outer, box); if (visible.length) rings.push(visible); continue; }
                // Across its longest side, so that large groups become few pieces.
                const places = queue.map(value => ({ value, at: middle(value) }));
                const spread = axis => places.reduce((most, { at }) => Math.max(most, at[axis]), -Infinity)
                    - places.reduce((least, { at }) => Math.min(least, at[axis]), Infinity);
                const axis = spread('y') > spread('x') ? 'y' : 'x', sorted = places.map(({ at }) => at[axis]).sort((a, b) => a - b);
                const half = sorted[sorted.length >> 1], split = half > sorted[0] + 1e-6 ? half - 1e-6 : half + 1e-6;
                pending.push(places.filter(({ at }) => at[axis] < split).map(({ value }) => value),
                    places.filter(({ at }) => at[axis] >= split).map(({ value }) => value));
            }
        }
        return rings;
    }

    /** Joined hexagons whose top floor looks the same; signature is null where nothing shows. */
    function flood(point, floors, signature) {
        const first = at(point);
        if (!tile(first)) return [];
        const tiles = new Map(), others = [];
        floors.forEach((item, index) => {
            const value = read(item);
            if (value) tiles.set(keyOf(value), { item, index }); else others.push({ item, index });
        });
        const look = value => {
            const { sample } = tile(value), own = tiles.get(keyOf(value));
            for (let index = others.length - 1; index >= 0; index--) {
                const other = others[index];
                if (own && other.index < own.index) break;
                if (floorContainsPoint(other.item, sample) && signature(other.item, sample) !== undefined) return signature(other.item, sample);
            }
            return own ? signature(own.item, sample) : null;
        };
        const target = look(first), visited = new Set([keyOf(first)]), cells = [first];
        for (let index = 0; index < cells.length; index++) for (const [x, y] of NEIGHBORS) {
            const next = { x: cells[index].x + x, y: cells[index].y + y }, key = keyOf(next);
            if (visited.has(key)) continue;
            visited.add(key);
            if (tile(next) && look(next) === target) cells.push(next);
        }
        return cells;
    }
    return { grid, at, has: value => Boolean(tile(value)), sample: value => tile(value).sample, ring: value => tile(value).ring,
        all: () => [...everything()].map(found => found.cell), brush, rectangle, circle, polygon, read, geometry, contours, flood };
}
