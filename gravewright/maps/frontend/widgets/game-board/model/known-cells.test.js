import assert from "node:assert/strict";
import test from "node:test";
import { tileUrl } from "./board-view.js";
import { eachCell, tileCells, traceCells } from "./known-cells.js";
import { TileFog } from "./tile-fog.js";
import { hexAt } from "../../../../static/gravewright_maps/hex-grid.js";

const manifest = { mapId: "m", width: 2048, height: 2048, tileSize: 512,
    levels: [{ lod: 0, width: 2048, height: 2048, columns: 4, rows: 4 }], tileUrlTemplate: "/t/{lod}/{x}/{y}.webp?v=3" };
const grid = (type) => ({ type, cellSize: 50, offsetX: 10, offsetY: 5 });
const state = (explored, sighted = []) => ({ fog: { enabled: false }, lighting: { mode: "none" }, exploration: { enabled: true, explored, sighted } });
const url = (fog, column, row) => tileUrl(fog.manifest(manifest), manifest.levels[0], column, row);

test("a cell is drawn where the grid has it", () => {
    for (const type of ["square", "hex-vertical", "hex-horizontal"]) {
        const points = [], context = { moveTo: (x, y) => points.push([x, y]), lineTo: (x, y) => points.push([x, y]), closePath() {} };
        traceCells(context, grid(type), [[2, 3, 3]]);
        const x = points.reduce((sum, point) => sum + point[0], 0) / points.length, y = points.reduce((sum, point) => sum + point[1], 0) / points.length;
        const at = { x: (x - 10) / 50, y: (y - 5) / 50 };
        assert.deepEqual(type === "square" ? { q: Math.floor(at.x), r: Math.floor(at.y) } : hexAt(type, at), { q: 3, r: 2 }, type);
        assert.equal(points.length, type === "square" ? 4 : 6);
    }
});

test("runs give every cell once", () => {
    const seen = [];
    eachCell(grid("hex-vertical"), [[0, 1, 3], [4, -1, -1]], (x, y, q, r) => seen.push([q, r]));
    assert.deepEqual(seen, [[1, 0], [2, 0], [3, 0], [-1, 4]]);
});

test("a cell on the edge of a tile reaches both", () => {
    const tiles = tileCells(grid("square"), [[0, 10, 10]], 512, 2);
    assert.deepEqual([...tiles.keys()].sort(), ["0:0", "1:0"]);
});

test("a discovered cell renews only its tiles, and exploring a sighted one renews none", () => {
    for (const type of ["square", "hex-vertical", "hex-horizontal"]) {
        const fog = new TileFog();
        assert.equal(fog.update(state([[1, 1, 1]], [[1, 2, 2]]), manifest, 50, false, grid(type)), true);
        const near = url(fog, 0, 0), far = url(fog, 3, 3);
        fog.update(state([[1, 1, 2]]), manifest, 50, false, grid(type));
        assert.equal(url(fog, 0, 0), near);
        fog.update(state([[1, 1, 2]], [[2, 2, 2]]), manifest, 50, false, grid(type));
        assert.notEqual(url(fog, 0, 0), near);
        assert.equal(url(fog, 3, 3), far);
    }
});

test("hiding a cell again never returns to an earlier address", () => {
    const fog = new TileFog(), seen = new Set();
    for (const value of [state([]), state([[1, 1, 1]]), state([]), { ...state([]), exploration: { enabled: false } }, state([])]) {
        assert.equal(fog.update(value, manifest, 50, false, grid("square")), true);
        const address = url(fog, 0, 0);
        assert.equal(seen.has(address), false);
        seen.add(address);
    }
});

test("the GM keeps the plain address", () => {
    const fog = new TileFog();
    assert.equal(fog.update(state([[1, 1, 1]]), manifest, 50, true, grid("square")), false);
    assert.equal(url(fog, 0, 0), "/t/0/0/0.webp?v=3");
});
