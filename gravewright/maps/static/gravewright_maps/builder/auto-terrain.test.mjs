import test from 'node:test';
import assert from 'node:assert/strict';
import { clone, defaultLayers, eraseFloorCells, floorContainsPoint, newDocument, paintTerrainCells } from './model.js';
import { createFloorPainter } from './floor-painter.js';
import { createHexTiles } from './hex-tiles.js';
import { detachDocumentAsset } from './asset-removal.js';
import { TERRAIN_KINDS, terrainReader, terrainRecipe, terrainSettings } from './auto-terrain.js';

const GRIDS = ['square', 'hex-vertical', 'hex-horizontal'];
const SETTINGS = { seed: 'wilds', variant: 'continent', waterPercent: null, theme: {} };
const COLORS = Object.fromEntries(TERRAIN_KINDS.map((kind, index) => [kind, `#0000${index}0`]));
function project(gridType, extra = {}) {
    const document = { ...newDocument(), layers: [...defaultLayers(), { id: 'above', name: 'Above', visible: true, locked: false }], columns: 20, rows: 14, cellSize: 32, ...extra };
    if (gridType !== 'square') document.gridType = gridType;
    return document;
}
function everyCell(document) {
    const hexes = createHexTiles(document);
    return hexes ? hexes.all() : Array.from({ length: document.columns * document.rows },
        (_, index) => ({ x: index % document.columns, y: Math.floor(index / document.columns) }));
}
const middle = (document, cell) => createHexTiles(document)?.sample(cell) || { x: cell.x + .5, y: cell.y + .5 };
const shown = (document, cell) => document.floors.findLast(floor => floorContainsPoint(floor, middle(document, cell)));
/** Bands of three kinds, so that neighbors differ and groups have several pieces. */
const at = ({ x, y }) => ['water', 'plains', 'woods'][((x + 2 * y) % 3 + 3) % 3];

for (const grid of GRIDS) {
    test(`${grid}: each cell gets its own terrain and the rest of the map stays`, () => {
        const document = project(grid), layerId = document.layers[0].id, all = everyCell(document);
        const old = { id: 'old', layerId, assetId: 'stone', x: 0, y: 0, width: 20, height: 14, rotation: 0 };
        const other = { ...old, id: 'other', layerId: document.layers[1].id };
        document.floors = [old, other];
        const cells = all.filter(cell => { const { x, y } = middle(document, cell); return x > 3 && x < 11 && y > 2 && y < 9; });
        assert.equal(paintTerrainCells(document, cells, { layerId, terrain: { at, colors: COLORS, assets: {}, settings: SETTINGS } }), true);
        assert.deepEqual(document.terrain, SETTINGS);
        assert.deepEqual(document.floors.find(floor => floor.id === 'other'), other);
        document.floors = document.floors.filter(floor => floor.id !== 'other');
        const inside = new Set(cells);
        for (const cell of all) {
            const floor = shown(document, cell);
            if (inside.has(cell)) assert.deepEqual(floor.paint, { color: COLORS[at(cell)], opacity: 1 });
            else assert.equal(floor.assetId, 'stone');
        }
    });

    test(`${grid}: one terrain over a whole map is few floors, and one cell of it can be erased`, () => {
        const document = project(grid, { columns: 60, rows: 60 }), layerId = document.layers[0].id, cells = everyCell(document);
        const terrain = { at: () => 'woods', colors: COLORS, assets: { woods: ['pines'] } };
        assert.equal(paintTerrainCells(document, cells, { layerId, terrain, onError: assert.fail }), true);
        assert.ok(document.floors.length <= 8, String(document.floors.length));
        assert.ok(document.floors.every(floor => floor.assetId === 'pines' && !floor.paint));
        const cell = cells[Math.floor(cells.length / 2)];
        assert.equal(eraseFloorCells(document, [cell], { layerId }).ok, true);
        assert.equal(shown(document, cell), undefined);
    });

    test(`${grid}: a world covers every cell of its project`, () => {
        const document = project(grid), recipe = terrainRecipe(document, SETTINGS);
        assert.deepEqual([recipe.columns, recipe.rows, recipe.gridType], [20, 14, grid]);
        const cells = everyCell(document), runs = cells.map(({ x, y }) => [y, x, x]);
        const read = terrainReader(recipe, { snow: runs.slice(0, 5), hills: runs.slice(5) });
        assert.deepEqual(cells.map(read), cells.map((_, index) => index < 5 ? 'snow' : 'hills'));
        assert.equal(read({ x: 500, y: 500 }), 'hills', 'a cell beyond the world has the closest terrain');
    });
}

test('a small or imported map still asks for a world that covers it', () => {
    assert.deepEqual([terrainRecipe(project('square', { columns: 3, rows: 5 }), SETTINGS)].map(value => [value.columns, value.rows])[0], [12, 12]);
    const imported = project('hex-vertical', { schemaVersion: 3, columns: 30, rows: 20, cellSize: 50,
        sceneGeometry: { width: 1500, height: 1000, gridSize: 100, gridOffsetX: -20, gridOffsetY: 0, imageScale: 1 } });
    const recipe = terrainRecipe(imported, SETTINGS);
    assert.deepEqual([recipe.columns, recipe.rows], [16, 12]);
});

test('the settings come from the project, then from its world, then from a new seed', () => {
    const recipe = { type: 'world', seed: 'old', variant: 'arid', waterPercent: 20, columns: 30, theme: { woods: { family: 'Pines' }, tree: { assetId: 'x' }, snow: null } };
    const document = { ...project('square'), procedural: { recipe } };
    assert.deepEqual(terrainSettings(document), { seed: 'old', variant: 'arid', waterPercent: 20, theme: { woods: { family: 'Pines' } } });
    assert.deepEqual(terrainSettings({ ...document, terrain: SETTINGS }), SETTINGS);
    document.procedural.recipe = { ...recipe, type: 'cave' };
    assert.notEqual(terrainSettings(document).seed, 'old');
});

test('the painter fills any shape, keeps the images of a gesture and refuses while loading', () => {
    const document = project('square'), layerId = document.layers[0].id, commits = [], errors = [], previews = [];
    let terrain = null, mode = 'rectangle';
    const painter = createFloorPainter({ getDocument: () => document,
        getOptions: () => ({ mode, size: 1, layerId, snap: false, editingMode: 'tiles', operation: 'terrain', assetIds: ['stone'], rotation: 0, terrain }),
        onPreview: candidate => previews.push(clone(candidate)), onCommit: (candidate, refs) => commits.push([candidate, refs]), onError: message => errors.push(message) });
    assert.equal(painter.start({ x: 1.2, y: 1.2 }), false);
    assert.deepEqual(errors, ['The terrain is still loading.']);
    terrain = { at: () => 'woods', colors: COLORS, assets: { woods: ['a', 'b', 'c'] }, settings: SETTINGS };
    painter.start({ x: 1.2, y: 1.2 }); painter.move({ x: 4.5, y: 3.5 });
    const first = previews.at(-1); painter.move({ x: 6.5, y: 5.5 });
    for (let y = 1; y < 4; y++) for (let x = 1; x < 5; x++)
        assert.equal(shown(previews.at(-1), { x, y }).assetId, shown(first, { x, y }).assetId);
    assert.equal(painter.end({ x: 6.5, y: 5.5 }), true);
    const [painted, refs] = commits[0];
    assert.deepEqual(refs, []); assert.deepEqual(painted.terrain, SETTINGS);
    assert.equal(everyCell(document).filter(cell => shown(painted, cell)).length, 30, 'whole cells, without the grid switch');
    Object.assign(document, painted); mode = 'fill';
    painter.start({ x: 15.5, y: 10.5 }); painter.end();
    assert.equal(everyCell(document).filter(cell => shown(commits[1][0], cell)).length, 280);
});

test('a terrain that does not fit leaves the project as it was', () => {
    const document = project('square'), before = clone(document), errors = [];
    const terrain = { at, colors: COLORS, assets: {}, settings: SETTINGS };
    assert.equal(paintTerrainCells(document, everyCell(document), { layerId: document.layers[0].id, terrain, maxObjects: 20, onError: value => errors.push(value) }), false);
    assert.deepEqual(document, before);
    assert.equal(paintTerrainCells(document, [{ x: 99, y: 0 }], { layerId: document.layers[0].id, terrain }), false);
});

test('a removed image leaves the automatic terrain', () => {
    const document = { ...project('square'), assets: [{ assetId: 'a', role: 'floor', family: 'Pines' }, { assetId: 'b', role: 'floor' }],
        terrain: { ...SETTINGS, theme: { woods: { family: 'Pines' }, snow: { assetId: 'b' }, hills: { assetId: 'c' } } } };
    assert.deepEqual(detachDocumentAsset(document, 'a').terrain.theme, { snow: { assetId: 'b' }, hills: { assetId: 'c' } });
    assert.deepEqual(detachDocumentAsset(document, 'b').terrain.theme, { woods: { family: 'Pines' }, hills: { assetId: 'c' } });
});
