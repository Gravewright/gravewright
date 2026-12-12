import test from 'node:test';
import assert from 'node:assert/strict';
import { newDocument, floorShapeRings } from './model.js';
import { floorGeometryError } from './floor-geometry.js';
import { wallProperties } from './wall-properties.js';
import { createRoom, roomOutline, ROOM_SHAPES } from './room-model.js';
import { applyBuilderLimits } from './limits.js';

const options = (document, extra = {}) => ({ layerId: document.layers[0].id, ...extra });
const area = ring => Math.abs(ring.reduce((sum, point, index) => {
    const next = ring[(index + 1) % ring.length]; return sum + point[0] * next[1] - next[0] * point[1];
}, 0)) / 2;

test('all room shapes produce one floor sharing every vertex with a closed wall circuit', () => {
    for (const shape of ROOM_SHAPES) {
        const source = newDocument(), original = structuredClone(source);
        const result = createRoom(source, { x: 3, y: 3 }, { x: 15, y: 11 }, options(source, { shape }));
        assert.ok(result.document, `${shape}: ${result.error}`);
        assert.deepEqual(source, original);
        const doc = result.document, ring = floorShapeRings(doc.floors[0])[0];
        assert.equal(doc.floors.length, 1); assert.equal(doc.walls.length, ring.length);
        assert.equal(doc.decorations.length, 0); assert.equal(doc.lights.length, 0);
        assert.equal(result.refs.length, ring.length + 1);
        assert.equal(new Set(result.refs.map(ref => ref.id)).size, result.refs.length);
        for (const [index, wall] of doc.walls.entries()) {
            assert.deepEqual([wall.x1, wall.y1], ring[index]);
            assert.deepEqual([wall.x2, wall.y2], ring[(index + 1) % ring.length]);
            assert.ok(Math.hypot(wall.x2 - wall.x1, wall.y2 - wall.y1) >= .1);
            assert.equal(wall.layerId, source.layers[0].id);
            assert.equal(wallProperties(wall).behavior.movement, 'block');
        }
        assert.equal(floorGeometryError(doc), null);
        if (shape === 'rectangle') assert.equal(area(ring), 96);
        if (shape === 'triangle') assert.equal(area(ring), 48);
        if (shape === 'hexagon') assert.equal(ring.length, 6);
        if (shape === 'octagon') assert.equal(ring.length, 8);
        if (shape === 'circle') assert.ok(Math.abs(area(ring) - Math.PI * 16) < .2);
        if (shape === 'ellipse') assert.ok(Math.abs(area(ring) - Math.PI * 24) < .25);
    }
});

test('reversing drag direction keeps geometry and circles stay circular inside a rectangular drag', () => {
    for (const shape of ROOM_SHAPES) {
        assert.deepEqual(roomOutline({ x: 2, y: 3 }, { x: 16, y: 11 }, { shape }),
            roomOutline({ x: 16, y: 11 }, { x: 2, y: 3 }, { shape }));
        assert.deepEqual(roomOutline({ x: 16, y: 3 }, { x: 2, y: 11 }, { shape }),
            roomOutline({ x: 2, y: 11 }, { x: 16, y: 3 }, { shape }));
    }
    const ring = roomOutline({ x: 2, y: 3 }, { x: 16, y: 11 }, { shape: 'circle' });
    for (const [x, y] of ring) assert.ok(Math.abs(Math.hypot(x - 9, y - 7) - 4) < 1e-12);
});

test('snap aligns only drag bounds, preserving fractional ellipse vertices and smooth small rooms', () => {
    const ring = roomOutline({ x: 2.1, y: 2.9 }, { x: 8.2, y: 6.9 }, { shape: 'ellipse', snap: true });
    assert.ok(ring.some(point => !Number.isInteger(point[0]) && !Number.isInteger(point[1])));
    assert.equal(Math.min(...ring.map(point => point[0])), 2);
    assert.equal(Math.max(...ring.map(point => point[1])), 7);
    const free = roomOutline({ x: 2.1, y: 2.9 }, { x: 8.2, y: 6.9 }, { shape: 'rectangle', snap: false });
    assert.deepEqual(free[0], [2.1, 2.9]);
    const source = newDocument();
    for (const width of [.5, 1, 4, 20]) {
        const result = createRoom(source, { x: 3, y: 3 }, { x: 3 + width, y: 3 + width }, options(source, { shape: 'circle', snap: false, thickness: .05 }));
        assert.ok(result.document, result.error);
        assert.ok(result.document.walls.length <= 96);
    }
});

test('bounds include wall thickness and acute miter corners, not only floor vertices', () => {
    const source = newDocument(), original = structuredClone(source);
    for (const shape of ROOM_SHAPES) {
        const result = createRoom(source, { x: 0, y: 0 }, { x: 6, y: 6 }, options(source, { shape, thickness: 1 }));
        assert.equal(result.error, 'The room and its walls must fit inside the map.');
    }
    // A triangle apex extends farther than half the wall thickness.
    assert.equal(createRoom(source, { x: 2, y: .3 }, { x: 8, y: 5.3 }, options(source, { shape: 'triangle', thickness: .5, snap: false })).error,
        'The room and its walls must fit inside the map.');
    source.sceneGeometry = { width: 647, height: 647 };
    source.columns = 10; source.rows = 10;
    const result = createRoom(source, { x: 8, y: 8 }, { x: 9.2, y: 9.2 }, options(source, { snap: false }));
    assert.equal(result.error, 'The room and its walls must fit inside the map.');
    delete source.sceneGeometry; source.columns = original.columns; source.rows = original.rows;
    assert.deepEqual(source, original);
});

test('invalid, tiny or protected rooms fail without modifying any part of the source', () => {
    const source = newDocument(), original = structuredClone(source);
    for (const extra of [{ shape: 'star' }, { thickness: NaN }, { thickness: 0 }, { thickness: 3 }, { layerId: 'missing' }]) {
        assert.ok(createRoom(source, { x: 2, y: 2 }, { x: 6, y: 6 }, options(source, extra)).error);
        assert.deepEqual(source, original);
    }
    for (const end of [{ x: 2, y: 2 }, { x: 2.1, y: 2.1 }, { x: NaN, y: 4 }]) {
        assert.equal(createRoom(source, { x: 2, y: 2 }, end, options(source)).error, 'Draw a larger room.');
    }
    for (const shape of ROOM_SHAPES) {
        assert.equal(createRoom(source, { x: 3, y: 3 }, { x: 4, y: 4 }, options(source, { shape, thickness: 2 })).error, 'Draw a larger room.');
    }
    for (const field of ['locked', 'visible']) {
        const copy = structuredClone(source); copy.layers[0][field] = field === 'locked';
        assert.equal(createRoom(copy, { x: 2, y: 2 }, { x: 6, y: 6 }, options(copy)).error,
            'Choose a visible, unlocked layer before drawing a room.');
    }
});

test('room creation honors materials, current object limit and existing authored objects atomically', () => {
    const source = newDocument();
    const floorAssetId = crypto.randomUUID(), wallAssetId = crypto.randomUUID();
    source.assets = [{ assetId: floorAssetId, role: 'floor' }, { assetId: wallAssetId, role: 'wall' }];
    source.decorations.push({ id: 'existing', layerId: source.layers[0].id, x: 1, y: 1, width: 1, height: 1 });
    const original = structuredClone(source), opts = options(source, { floorAssetId, wallAssetId });
    assert.equal(createRoom(source, { x: 3, y: 3 }, { x: 8, y: 8 }, { ...opts, maxObjects: 5 }).error, 'This map has reached the object limit.');
    const result = createRoom(source, { x: 3, y: 3 }, { x: 8, y: 8 }, { ...opts, maxObjects: 6 });
    assert.equal(result.document.floors[0].assetId, floorAssetId);
    assert.ok(result.document.walls.every(wall => wall.assetId === wallAssetId));
    assert.deepEqual(result.document.decorations, source.decorations); assert.deepEqual(source, original);
    assert.ok(createRoom(source, { x: 3, y: 3 }, { x: 8, y: 8 }, { ...opts, floorAssetId: wallAssetId }).error);
    try {
        applyBuilderLimits({ maxObjects: 4 });
        assert.equal(createRoom(source, { x: 3, y: 3 }, { x: 8, y: 8 }, opts).error, 'This map has reached the object limit.');
    } finally { applyBuilderLimits(); }
});

test('room creation observes aggregate floor geometry budgets before publishing a candidate', () => {
    const source = newDocument(), original = structuredClone(source);
    try {
        applyBuilderLimits({ maxFloorDocumentPoints: 3 });
        assert.equal(createRoom(source, { x: 3, y: 3 }, { x: 8, y: 8 }, options(source)).error, 'The map has too many floor shape points.');
        applyBuilderLimits({ maxPaintPixels: 10 });
        assert.equal(createRoom(source, { x: 3, y: 3 }, { x: 8, y: 8 }, options(source)).error, 'The map has too many overlapping painted surfaces.');
        assert.deepEqual(source, original);
    } finally { applyBuilderLimits(); }
});
