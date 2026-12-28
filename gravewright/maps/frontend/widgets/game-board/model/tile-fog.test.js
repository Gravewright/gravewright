import assert from "node:assert/strict";
import test from "node:test";
import { tileUrl } from "./board-view.js";
import { TileFog } from "./tile-fog.js";

const manifest = { mapId: "m", width: 2048, height: 2048, tileSize: 512, maxLod: 0,
    levels: [{ lod: 0, width: 2048, height: 2048, columns: 4, rows: 4 }], tileUrlTemplate: "/t/{lod}/{x}/{y}.webp?v=3" };
const circle = (x, y, mode = "reveal") => ({ mode, shape: "circle", geom: { center_x_cells: x, center_y_cells: y, radius_cells: 1 } });
const scene = (ops, more = {}) => ({ lighting: { mode: "manual" }, fog: { enabled: true, baseline: "hide_all", ops, ...more } });
const url = (fog, column, row) => tileUrl(fog.manifest(manifest), manifest.levels[0], column, row);

test("a stroke renews only the tiles it reaches", () => {
    const fog = new TileFog();
    assert.equal(fog.update(scene([circle(1, 1)]), manifest, 70), true);
    const near = url(fog, 0, 0), far = url(fog, 3, 3);
    assert.match(near, /\?v=3&fog=\d+$/);
    assert.equal(fog.update(scene([circle(1, 1), circle(3, 1)]), manifest, 70), true);
    assert.notEqual(url(fog, 0, 0), near);
    assert.equal(url(fog, 3, 3), far);
});

test("the same fog delivered again keeps every address", () => {
    const fog = new TileFog();
    fog.update(scene([circle(1, 1)]), manifest, 70);
    const before = url(fog, 0, 0);
    assert.equal(fog.update(scene([circle(1, 1)]), manifest, 70), false);
    assert.equal(url(fog, 0, 0), before);
});

test("undoing a stroke or turning the fog off never returns to an earlier address", () => {
    const fog = new TileFog(), seen = new Set();
    for (const state of [scene([]), scene([circle(1, 1)]), scene([]), scene([], { enabled: false }), scene([])]) {
        assert.equal(fog.update(state, manifest, 70), true);
        const address = url(fog, 0, 0);
        assert.equal(seen.has(address), false);
        seen.add(address);
    }
});

test("polygons and squares count by their extent", () => {
    const fog = new TileFog();
    fog.update(scene([]), manifest, 70);
    const before = [url(fog, 0, 0), url(fog, 1, 0), url(fog, 3, 0)];
    fog.update(scene([{ mode: "reveal", shape: "polygon", geom: { points_cells: [[1, 1], [10, 1], [10, 3]] } }]), manifest, 70);
    const after = [url(fog, 0, 0), url(fog, 1, 0), url(fog, 3, 0)];
    assert.deepEqual(after.map((address, index) => address === before[index]), [false, false, true]);
});

test("the GM and scenes without fog keep the plain address", () => {
    for (const [state, gm] of [[scene([circle(1, 1)]), true], [scene([], { enabled: false }), false],
        [{ ...scene([]), lighting: { mode: "dynamic" } }, false]]) {
        const fog = new TileFog();
        assert.equal(fog.update(state, manifest, 70, gm), false);
        assert.equal(url(fog, 0, 0), "/t/0/0/0.webp?v=3");
    }
});
