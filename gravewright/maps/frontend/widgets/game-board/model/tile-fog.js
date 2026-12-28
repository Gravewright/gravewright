/**
 * Gives a player's map tiles a new address when the fog over them, or the cells the party knows, change.
 *
 * The server paints covered pixels black, so a tile loaded before a stroke is outdated after it.
 * Only the tiles that change reaches are requested again. The GM always receives whole tiles.
 */
import { tileCells } from "./known-cells.js";

let revisions = 0;

const bounds = (op) => {
    const geom = op.geom ?? {};
    if (op.shape === "polygon") {
        const xs = (geom.points_cells ?? []).map((point) => point[0]), ys = (geom.points_cells ?? []).map((point) => point[1]);
        return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    }
    const reach = op.shape === "circle" ? geom.radius_cells ?? 0 : (geom.size_cells ?? 0) / 2;
    const x = geom.center_x_cells ?? 0, y = geom.center_y_cells ?? 0;
    return [x - reach, y - reach, x + reach, y + reach];
};

export class TileFog {
    #key;
    #map;
    #strokes;
    #baseline;
    #tiles = new Map();
    #source;
    #grid;
    #cells;
    #levels = new Map();

    /** Reads the current fog. True when tiles already planned may have a new address. */
    update(state, manifest, cell, gm, grid) {
        const fog = !gm && state?.fog?.enabled && state.lighting?.mode === "manual" ? state.fog : undefined;
        const source = [state?.fog, state?.lighting?.mode, manifest?.mapId, manifest?.width, manifest?.height, cell, gm,
            state?.exploration, grid?.type, grid?.offsetX, grid?.offsetY];
        if (this.#source?.every((value, index) => value === source[index])) return false;
        this.#source = source;
        if (manifest?.mapId !== this.#map) {
            this.#map = manifest?.mapId;
            this.#tiles.clear();
            this.#key = undefined;
        }
        const known = !gm && state?.exploration?.enabled ? state.exploration : undefined;
        const key = (fog || known) && JSON.stringify([fog && [fog.baseline, fog.ops], known && [known.explored, known.sighted,
            grid?.type, grid?.offsetX, grid?.offsetY], cell, manifest?.width, manifest?.height]);
        if (key === this.#key) return false;
        this.#key = key;
        this.#grid = { ...grid, cellSize: cell };
        this.#cells = known && [...known.explored, ...known.sighted];
        this.#levels.clear();
        this.#baseline = fog?.baseline;
        this.#strokes = fog?.ops.map((op) => ({ text: JSON.stringify(op), box: bounds(op).map((value) => value * cell) }));
        return true;
    }

    /** The manifest whose tile addresses follow the fog. */
    manifest(manifest) {
        return manifest && { ...manifest, tileRevision: (level, column, row) => this.#revision(manifest, level, column, row) };
    }

    #revision(manifest, level, column, row) {
        const id = `${level.lod}:${column}:${row}`;
        const known = this.#tiles.get(id);
        if (known && known.key === this.#key) return known.revision;
        if (!known && !this.#strokes && !this.#cells) return 0;
        const size = manifest.tileSize * (manifest.width / level.width);
        // One pixel of the server's fog raster can cover several map pixels.
        const edge = 2 * Math.max(1, Math.max(manifest.width, manifest.height) / 2048);
        const left = column * size - edge, top = row * size - edge, right = left + size + 2 * edge, bottom = top + size + 2 * edge;
        let signature = this.#strokes ? this.#baseline + this.#strokes
            .filter(({ box }) => box[0] < right && box[2] > left && box[1] < bottom && box[3] > top)
            .map(({ text }) => text).join() : "";
        if (this.#cells) {
            if (!this.#levels.has(level.lod)) this.#levels.set(level.lod, tileCells(this.#grid, this.#cells, size, edge));
            signature += `|${this.#levels.get(level.lod).get(`${column}:${row}`) ?? ""}`;
        }
        const revision = known?.signature === signature ? known.revision : revisions += 1;
        this.#tiles.set(id, { key: this.#key, signature, revision });
        return revision;
    }
}
