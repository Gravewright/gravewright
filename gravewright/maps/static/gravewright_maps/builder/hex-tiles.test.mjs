import test from 'node:test';
import assert from 'node:assert/strict';
import { hexCenter } from '../hex-grid.js';
import { createHexTiles, hexGrid, hexPattern, hexTexture, snapToHex, tileArtBounds, tileArtSize } from './hex-tiles.js';
import { documentGridType, eraseFloorCells, floodFloorCells, floorBrushCells, floorCircleCells, floorPolygonCells, floorRectangleCells,
    newDocument, normalizeDocument, paintFloorCells, sampleFloor, setGridType, snapWallSegment, translateSelection } from './model.js';
import { floorGeometryError, floorRegionHasArea, floorShapeRings } from './floor-geometry.js';

const project = (gridType = 'hex-vertical', extra = {}) => ({ ...newDocument('Hexes'), columns: 10, rows: 8, gridType, ...extra });
const area = ring => Math.abs(ring.reduce((sum, [x, y], index) => {
    const [nextX, nextY] = ring[(index + 1) % ring.length]; return sum + x * nextY - nextX * y;
}, 0)) / 2;
const options = (document, extra = {}) => ({ layerId: document.layers[0].id, ...extra });
const paint = (document, cells, extra) => assert.equal(paintFloorCells(document, cells, options(document, extra)), true);
const center = (type, x, y) => hexCenter(type, { q: x, r: y });

test('a project is square until a hexagonal grid is chosen, and going back leaves no trace', () => {
    const document = newDocument('Map'), before = structuredClone(document);
    assert.equal(hexGrid(document), null);
    assert.equal(createHexTiles(document), null);
    assert.equal(setGridType(document, 'hex-horizontal'), true);
    assert.equal(documentGridType(normalizeDocument(document)), 'hex-horizontal');
    assert.equal(setGridType(document, 'square'), true);
    assert.deepEqual(document, before);
    assert.equal(setGridType(document, 'triangle'), false);
    assert.throws(() => normalizeDocument({ ...document, gridType: 'triangle' }), /grid type/);
});

for (const type of ['hex-vertical', 'hex-horizontal']) {
    test(`${type}: the cells of a map cover it exactly once`, () => {
        const document = project(type), hexes = createHexTiles(document), cells = hexes.all();
        assert.equal(new Set(cells.map(cell => `${cell.x}:${cell.y}`)).size, cells.length);
        const total = cells.reduce((sum, cell) => sum + area(hexes.ring(cell)), 0);
        assert.ok(Math.abs(total - 80) < .02, `${total}`);
    });

    test(`${type}: a click paints one hexagon, painting again changes nothing and erasing removes it`, () => {
        const document = project(type), point = center(type, 3, 2);
        const cells = floorBrushCells(document, point);
        assert.deepEqual(cells, [{ x: 3, y: 2 }]);
        paint(document, cells);
        assert.equal(document.floors.length, 1);
        assert.deepEqual(createHexTiles(document).read(document.floors[0]), { x: 3, y: 2 });
        assert.equal(sampleFloor(document, point, options(document)).id, document.floors[0].id);
        const before = structuredClone(document.floors);
        paint(document, cells);
        assert.deepEqual(document.floors, before);
        assert.deepEqual(eraseFloorCells(document, cells, options(document)), { ok: true, changed: true });
        assert.deepEqual(document.floors, []);
    });

    test(`${type}: neighbors keep their own floors when one is repainted or erased`, () => {
        const document = project(type, { assets: [{ assetId: 'grass', role: 'floor' }] });
        const point = center(type, 3, 2), cells = floorBrushCells(document, point, point, 3);
        assert.equal(cells.length, 7);
        paint(document, cells);
        const ids = new Set(document.floors.map(item => item.id));
        paint(document, [{ x: 3, y: 2 }], { assetIds: ['grass'] });
        assert.equal(document.floors.length, 7);
        assert.equal(document.floors.filter(item => ids.has(item.id)).length, 6);
        eraseFloorCells(document, [{ x: 3, y: 2 }], options(document));
        assert.equal(document.floors.length, 6);
        assert.ok(document.floors.every(item => ids.has(item.id) && !item.shape.cuts.length));
    });

    test(`${type}: erasing hexagons one by one leaves nothing of a larger floor in them`, () => {
        const document = project(type), layerId = document.layers[0].id;
        document.floors.push({ id: 'ground', layerId, assetId: null, x: 0, y: 0, width: 10, height: 8, rotation: 0 });
        const hexes = createHexTiles(document), point = center(type, 3, 2), cells = floorBrushCells(document, point, point, 3);
        for (const cell of cells) assert.equal(eraseFloorCells(document, [cell], options(document)).ok, true);
        const [ground] = document.floors;
        assert.equal(document.floors.length, 1);
        assert.equal(floorRegionHasArea(floorShapeRings(ground), floorShapeRings(ground, 'cuts'), hexes.contours(cells)), false);
    });

    test(`${type}: the bucket fills across hexagon sides and stops at other materials`, () => {
        const document = project(type), hexes = createHexTiles(document), wall = hexes.all().filter(cell => (type === 'hex-vertical' ? cell.y : cell.x) === 4);
        paint(document, wall);
        const filled = floodFloorCells(document, center(type, 1, 1), options(document));
        assert.ok(filled.length > 20);
        assert.ok(filled.every(cell => (type === 'hex-vertical' ? cell.y : cell.x) < 4));
        assert.equal(floodFloorCells(document, center(type, ...(type === 'hex-vertical' ? [2, 4] : [4, 2])), options(document)).length, wall.length);
    });

    test(`${type}: walls join hexagon corners`, () => {
        const document = project(type), middle = center(type, 3, 2);
        const { x1, y1, x2, y2 } = snapWallSegment(document, middle, { x: middle.x + 1, y: middle.y + 1 });
        for (const [x, y] of [[x1, y1], [x2, y2]]) {
            const corner = snapToHex(document, { x, y }, 'corner');
            assert.ok(Math.hypot(corner.x - x, corner.y - y) < 1e-9);
        }
    });

    test(`${type}: a hexagon moved by whole cells is still a hexagon`, () => {
        const document = project(type), from = center(type, 3, 2), to = center(type, 4, 1);
        paint(document, [{ x: 3, y: 2 }]);
        assert.equal(translateSelection(document, [{ kind: 'floors', id: document.floors[0].id }], to.x - from.x, to.y - from.y), true);
        assert.deepEqual(createHexTiles(document).read(document.floors[0]), { x: 4, y: 1 });
    });
}

test('areas follow the centers of the hexagons, and a small one still paints where it began', () => {
    const document = project(), hexes = createHexTiles(document), start = center('hex-vertical', 2, 2);
    const inside = cell => { const { x, y } = hexes.sample(cell); return x >= 2 && x <= 6 && y >= 2 && y <= 5; };
    const expected = hexes.all().filter(inside).length;
    assert.equal(floorRectangleCells(document, { x: 2, y: 2 }, { x: 6, y: 5 }).filter(inside).length, expected);
    assert.equal(floorPolygonCells(document, [{ x: 2, y: 2 }, { x: 6, y: 2 }, { x: 6, y: 5 }, { x: 2, y: 5 }]).length, expected);
    assert.equal(floorCircleCells(document, start, { x: start.x + 1.01, y: start.y }).length, 7);
    assert.deepEqual(floorCircleCells(document, { x: start.x + .1, y: start.y }, { x: start.x + .12, y: start.y }), [{ x: 2, y: 2 }]);
});

test('a fast stroke paints a joined line of hexagons', () => {
    const document = project(), cells = floorBrushCells(document, { x: .5, y: .6 }, { x: 9, y: 7 });
    const near = (a, b) => Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y), Math.abs(a.x + a.y - b.x - b.y)) === 1;
    for (let index = 1; index < cells.length; index++) assert.ok(near(cells[index - 1], cells[index]));
});

test('groups with holes and very large groups become polygons within the floor limits', () => {
    const document = project('hex-vertical', { columns: 60, rows: 50 }), hexes = createHexTiles(document), all = hexes.all();
    const total = rings => rings.reduce((sum, ring) => sum + area(ring), 0);
    const hole = all.filter(cell => !(cell.x === 10 && cell.y === 10));
    for (const cells of [all, hole]) {
        const rings = hexes.contours(cells);
        assert.ok(rings.every(ring => ring.length <= 256));
        assert.ok(Math.abs(total(rings) - cells.reduce((sum, cell) => sum + area(hexes.ring(cell)), 0)) < .02);
    }
});

test('filling a whole map keeps the project within its limits', () => {
    const document = project('hex-horizontal', { columns: 40, rows: 30 }), hexes = createHexTiles(document);
    paint(document, hexes.all());
    assert.ok(document.floors.length > 1300);
    assert.equal(floorGeometryError(document), null);
    assert.equal(floodFloorCells(document, { x: 20, y: 15 }, options(document)).length, document.floors.length);
});

test('an imported scene paints the hexagons of its own grid', () => {
    const document = project('hex-vertical', { columns: 10, rows: 10, cellSize: 100, sceneGeometry: {
        width: 1000, height: 1000, gridSize: 40, gridOffsetX: 10, gridOffsetY: 15, imageScale: 2 } });
    assert.deepEqual(hexGrid(document), { type: 'hex-vertical', cell: .8, x: .2, y: .3 });
    const point = { x: .2 + .5 * .8, y: .3 + .8 / Math.sqrt(3) };
    assert.deepEqual(floorBrushCells(document, point), [{ x: 0, y: 0 }]);
    paint(document, [{ x: 0, y: 0 }]);
    assert.ok(Math.abs(document.floors[0].width - .824) < .001);
    assert.deepEqual(createHexTiles(document).read(document.floors[0]), { x: 0, y: 0 });
});

test('the grid pattern repeats every hexagon in one direction and every two lines in the other', () => {
    const vertical = hexPattern('hex-vertical', 2), horizontal = hexPattern('hex-horizontal', 2);
    assert.equal(vertical.width, 2);
    assert.ok(Math.abs(vertical.height - 2 * Math.sqrt(3)) < 1e-9);
    assert.deepEqual([horizontal.width, horizontal.height], [vertical.height, vertical.width]);
});

/** RGBA pixels of a picture given by a function of its position from 0 to 1. */
function picture(width, height, opaque) {
    const pixels = new Uint8ClampedArray(width * height * 4);
    for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) pixels[(y * width + x) * 4 + 3] = opaque((x + .5) / width, (y + .5) / height) ? 255 : 0;
    return pixels;
}
const flatHexagon = (x, y) => Math.abs(y - .5) <= .5 && Math.abs(x - .5) <= .5 - Math.abs(y - .5) / 2;

test('an image cut out as a tile is recognized by its empty corners, without its padding', () => {
    assert.deepEqual(tileArtBounds(picture(128, 114, flatHexagon), 128, 114), { x: 0, y: 0, width: 128, height: 114 });
    const padded = tileArtBounds(picture(160, 160, (x, y) => flatHexagon((x - .1) / .8, (y - .2) / .6)), 160, 160);
    assert.deepEqual(padded, { x: 16, y: 32, width: 128, height: 96 });
    assert.equal(tileArtBounds(picture(64, 64, () => true), 64, 64), null, 'a texture fills its rectangle');
    assert.equal(tileArtBounds(picture(64, 64, (x, y) => x > .2 && x < .8 && y > .2 && y < .8), 64, 64), null, 'padding does not make a tile');
    assert.equal(tileArtBounds(picture(8, 8, () => false), 8, 8), null);
});

test('hexagonal art fills its hexagon and other shapes keep their proportions', () => {
    const [width, height] = tileArtSize('hex-horizontal', 128, 114);
    assert.ok(Math.abs(width - 1.02 * 2 / Math.sqrt(3)) < 1e-9 && Math.abs(height - 1.02) < 1e-9);
    const circle = tileArtSize('hex-horizontal', 84, 84);
    assert.ok(Math.abs(circle[0] - 1.02) < 1e-9 && Math.abs(circle[1] - 1.02) < 1e-9);
    const upright = tileArtSize('hex-horizontal', 100, 115.47);
    assert.ok(Math.abs(upright[0] / upright[1] - 100 / 115.47) < 1e-9);
});

for (const type of ['hex-vertical', 'hex-horizontal']) test(`${type}: a tile texture repeats on every hexagon of the grid`, () => {
    const document = project(type, { sceneGeometry: { width: 600, height: 400, gridSize: 50, gridOffsetX: 10, gridOffsetY: -5 } });
    const grid = hexGrid(document), tiles = createHexTiles(document), texture = hexTexture(grid, { width: 128, height: 114 });
    for (const cell of tiles.all()) {
        const middle = center(type, cell.x, cell.y);
        const along = (value, period) => ((value % period) + period) % period;
        const x = along(middle.x * grid.cell, texture.width), y = along(middle.y * grid.cell, texture.height);
        const same = (a, b, period) => Math.min(along(a - b, period), along(b - a, period)) < 1e-6;
        assert.ok(texture.images.some(image => same(image.x, x, texture.width) && same(image.y, y, texture.height)), JSON.stringify(cell));
    }
    // Two hexagons per period, plus the copies cut by its borders.
    const inside = texture.images.filter(({ x, y }) => x >= -1e-9 && y >= -1e-9 && x < texture.width - 1e-9 && y < texture.height - 1e-9);
    assert.equal(inside.length, 2);
    const turned = hexTexture(grid, { width: 114, height: 128 }, 90), upright = hexTexture(grid, { width: 128, height: 114 });
    assert.ok(Math.abs(turned.imageWidth - upright.imageHeight) < 1e-9 && Math.abs(turned.imageHeight - upright.imageWidth) < 1e-9);
});
