/** Closed rooms share one contour between their floor and native collision walls. */
import { objectKinds, documentBounds } from './model.js';
import { floorShapeFromRings, floorShapeRings, floorGeometryError } from './floor-geometry.js';
import { wallJoinGeometry } from './wall-joins.js';
import { builderLimits } from './limits.js';

export const ROOM_SHAPES = Object.freeze(['rectangle', 'circle', 'ellipse', 'triangle', 'hexagon', 'octagon']);
const minimumEdge = .1000001;
const edgeLength = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const usable = ring => ring.every((point, index) => edgeLength(point, ring[(index + 1) % ring.length]) >= minimumEdge);

/** Snap only drag bounds. Rounded vertices must stay on their continuous curve. */
export function roomOutline(start, end, { shape = 'rectangle', snap = true } = {}) {
    if (!ROOM_SHAPES.includes(shape) || ![start?.x, start?.y, end?.x, end?.y].every(Number.isFinite)) return null;
    const point = value => snap ? Math.round(value) : value;
    const left = Math.min(point(start.x), point(end.x)), top = Math.min(point(start.y), point(end.y));
    const width = Math.abs(point(end.x) - point(start.x)), height = Math.abs(point(end.y) - point(start.y));
    if (width < .5 || height < .5) return null;
    if (shape === 'rectangle') return [[left, top], [left + width, top], [left + width, top + height], [left, top + height]];
    if (shape === 'triangle') return [[left + width / 2, top], [left + width, top + height], [left, top + height]];
    const cx = left + width / 2, cy = top + height / 2;
    const rx = shape === 'circle' ? Math.min(width, height) / 2 : width / 2;
    const ry = shape === 'circle' ? rx : height / 2;
    const polygon = count => {
        const ring = Array.from({ length: count }, (_, index) => {
            const angle = index * Math.PI * 2 / count;
            return [Math.cos(angle), Math.sin(angle)];
        });
        // Regular polygon templates fill the drag box on both axes.
        const scaleY = Math.max(...ring.map(point => Math.abs(point[1])));
        return ring.map(([x, y]) => [cx + x * rx, cy + y * ry / scaleY]);
    };
    if (shape === 'hexagon' || shape === 'octagon') return polygon(shape === 'hexagon' ? 6 : 8);
    let count = Math.min(96, Math.max(16, Math.ceil(Math.PI / Math.acos(Math.max(-1, 1 - .01 / Math.max(rx, ry))) / 4) * 4));
    while (count >= 12) {
        const ring = polygon(count);
        if (usable(ring)) return ring;
        count -= 4;
    }
    return null;
}

function artworkFits(walls, bounds) {
    const spans = walls.map(wall => ({ wall, x1: wall.x1, y1: wall.y1, x2: wall.x2, y2: wall.y2 }));
    const geometry = wallJoinGeometry({ walls, doors: [] }, spans);
    for (const frame of geometry.values()) for (const ring of frame.polygons) for (const [u, v] of ring) {
        const x = frame.origin.x + u * frame.direction.x - v * frame.direction.y;
        const y = frame.origin.y + u * frame.direction.y + v * frame.direction.x;
        if (x < -1e-8 || y < -1e-8 || x > bounds.width + 1e-8 || y > bounds.height + 1e-8) return false;
    }
    return true;
}

/** Return an immutable candidate. Callers commit its floor and walls as one undo step. */
export function createRoom(document, start, end, {
    shape = 'rectangle', snap = true, thickness = .2, floorAssetId = null, wallAssetId = null,
    layerId, maxObjects = builderLimits.maxObjects,
} = {}) {
    const failure = error => ({ error });
    const layer = document.layers?.find(item => item.id === layerId);
    if (!layer || layer.visible === false || layer.locked) return failure('Choose a visible, unlocked layer before drawing a room.');
    if (!ROOM_SHAPES.includes(shape)) return failure('Choose a valid room shape.');
    if (!Number.isFinite(thickness) || thickness < .05 || thickness > 2) return failure('Invalid wall thickness.');
    for (const [assetId, role] of [[floorAssetId, 'floor'], [wallAssetId, 'wall']]) {
        if (assetId !== null && !document.assets?.some(asset => asset.assetId === assetId && asset.role === role)) return failure('Classify this asset before painting with it.');
    }
    if (!Number.isSafeInteger(maxObjects) || maxObjects < 1 || maxObjects > builderLimits.maxObjects) return failure('This map has reached the object limit.');
    const outline = roomOutline(start, end, { shape, snap });
    if (!outline || !usable(outline)) return failure('Draw a larger room.');
    const bounds = documentBounds(document);
    if (outline.some(([x, y]) => x < 0 || y < 0 || x > bounds.width || y > bounds.height)) return failure('The room and its walls must fit inside the map.');
    const count = objectKinds.reduce((total, kind) => total + (document[kind]?.length || 0), 0);
    if (count + outline.length + 1 > maxObjects) return failure('This map has reached the object limit.');
    const floor = { id: crypto.randomUUID(), layerId, assetId: floorAssetId, rotation: 0, ...floorShapeFromRings([outline]) };
    // Use the saved floor's coordinates so even normalized round-off is shared.
    const ring = floorShapeRings(floor)[0];
    if (!usable(ring)) return failure('Draw a larger room.');
    const center = ring.reduce((sum, point) => [sum[0] + point[0] / ring.length, sum[1] + point[1] / ring.length], [0, 0]);
    if (ring.some((point, index) => {
        const next = ring[(index + 1) % ring.length];
        const distance = Math.abs((next[0] - point[0]) * (center[1] - point[1]) - (next[1] - point[1]) * (center[0] - point[0])) / edgeLength(point, next);
        return distance <= thickness / 2;
    })) return failure('Draw a larger room.');
    const walls = ring.map(([x1, y1], index) => {
        const [x2, y2] = ring[(index + 1) % ring.length];
        return { id: crypto.randomUUID(), layerId, assetId: wallAssetId, x1, y1, x2, y2, thickness };
    });
    if (!artworkFits(walls, bounds)) return failure('The room and its walls must fit inside the map.');
    const candidate = { ...document, floors: [...(document.floors || []), floor], walls: [...(document.walls || []), ...walls] };
    const error = floorGeometryError(candidate);
    if (error) return failure(error);
    return { document: candidate, refs: [{ kind: 'floors', id: floor.id }, ...walls.map(wall => ({ kind: 'walls', id: wall.id }))] };
}
