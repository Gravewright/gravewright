/** Automatic terrain: the biomes of a generated world, painted where the GM draws. */
import { isHex, hexCenter } from '../hex-grid.js';
import { documentBounds } from './document-bounds.js';
import { hexGrid, createHexTiles } from './hex-tiles.js';
import { builderLimits } from './limits.js';
import { familyAssetIds } from './model.js';
import { randomSeed, SLOT_NAMES } from './dungeon-generator.js';

export const TERRAIN_KINDS = ['water', 'beach', 'plains', 'woods', 'desert', 'swamp', 'hills', 'mountains', 'snow'];
const VARIANTS = ['continent', 'archipelago', 'frozen', 'arid'];
const MIN_CELLS = 12;
const pick = ({ seed, variant, waterPercent, theme }) => ({ seed, variant, waterPercent: waterPercent ?? null,
    theme: Object.fromEntries(TERRAIN_KINDS.filter(kind => theme?.[kind]).map(kind => [kind, theme[kind]])) });

/** The terrain a project was painted with, or that of the world it was generated from. */
export function terrainSettings(document) {
    if (document.terrain) return pick(document.terrain);
    const recipe = document.procedural?.recipe;
    if (recipe?.type === 'world') return pick(recipe);
    return { seed: randomSeed(), variant: VARIANTS[0], waterPercent: null, theme: {} };
}

/** The world map that covers a project cell by cell. */
export function terrainRecipe(document, settings) {
    const bounds = documentBounds(document), grid = hexGrid(document);
    const cells = (length, origin) => grid ? Math.ceil((length - origin) / grid.cell - 1e-6) : Math.ceil(length - 1e-6);
    const limit = (value, most) => Math.max(MIN_CELLS, Math.min(most, value));
    return { seed: settings.seed, variant: settings.variant, waterPercent: settings.waterPercent, cellSize: 16,
        columns: limit(cells(bounds.width, grid?.x || 0), builderLimits.maxColumns),
        rows: limit(cells(bounds.height, grid?.y || 0), builderLimits.maxRows), gridType: document.gridType || 'square' };
}

/** Which terrain each cell has; a cell beyond the world has that of the closest one. */
export function terrainReader({ columns, rows, gridType }, terrain) {
    const known = new Map();
    for (const [kind, runs] of Object.entries(terrain)) for (const [r, first, last] of runs) {
        for (let q = first; q <= last; q++) known.set(`${q}:${r}`, kind);
    }
    const hexes = isHex(gridType) ? createHexTiles({ columns, rows, cellSize: 1, gridType }) : null;
    const within = (value, most) => Math.max(0, Math.min(most - .001, value));
    return ({ x, y }) => {
        const own = known.get(`${x}:${y}`);
        if (own) return own;
        const center = hexes ? hexCenter(gridType, { q: x, r: y }) : { x, y };
        const point = { x: within(center.x, columns), y: within(center.y, rows) };
        const near = hexes ? hexes.at(point) : { x: Math.floor(point.x), y: Math.floor(point.y) };
        return known.get(`${near.x}:${near.y}`) || 'plains';
    };
}

export function createAutoTerrain({ root, state, t, signal, api, library, dungeons, isBusy, cancelDrawing, commit, remember, notify }) {
    const $ = selector => root.querySelector(selector), field = name => $(`[data-builder-terrain-field=${name}]`);
    let stale = true, key = '', reader = null, colors = null, request = null;

    function settings() {
        if (state.autoTerrain?.project !== state.id) state.autoTerrain = { project: state.id, ...terrainSettings(state.document) };
        return state.autoTerrain;
    }
    function change(values) {
        cancelDrawing(); Object.assign(settings(), values); remember(); render(); load();
    }
    /** Ask for the terrain of these settings unless it is already here or on its way. */
    function load(retry = false) {
        const recipe = terrainRecipe(state.document, settings()), next = JSON.stringify(recipe);
        if (key === next && (reader || request || !retry)) return;
        request?.abort(); key = next; reader = null;
        const current = request = new AbortController();
        api('/dungeons/terrain', { recipe }, 'POST', { signal: current.signal }).then(result => {
            if (request !== current) return;
            reader = terrainReader(recipe, result.terrain); colors = result.colors;
        }, cause => {
            if (request === current && !signal.aborted) notify(cause.message, [], 'error');
        }).finally(() => { if (request === current) request = null; });
    }
    function brush() {
        load(true);
        if (!reader) return null;
        const chosen = pick(settings());
        return { at: reader, colors, settings: chosen, assets: Object.fromEntries(Object.entries(chosen.theme).map(([kind, value]) => [kind,
            (value.family ? familyAssetIds(state.document, 'floor', value.family) : [value.assetId]).filter(id => library.assetById(id))])) };
    }
    /** The choices are written again when the panel shows; the library changes often. */
    function render() {
        if ($('[data-builder-auto-terrain]').hidden) { stale = true; return; }
        stale = false;
        const values = settings();
        for (const name of ['variant', 'waterPercent', 'seed']) {
            if (document.activeElement !== field(name)) field(name).value = values[name] ?? '';
        }
        for (const select of root.querySelectorAll('[data-builder-terrain-material]')) {
            dungeons.materialOptions(select, select.dataset.builderTerrainMaterial, values.theme[select.dataset.builderTerrainMaterial]);
        }
        update();
    }
    function update() {
        if (stale || state.autoTerrain?.project !== state.id) { render(); return; }
        const off = isBusy() || state.preview;
        for (const control of $('[data-builder-auto-terrain]').querySelectorAll('input, select, button')) control.disabled = off;
    }

    const list = $('[data-builder-terrain-materials]');
    for (const kind of TERRAIN_KINDS) {
        const label = document.createElement('label'), select = document.createElement('select');
        select.dataset.builderTerrainMaterial = kind; label.append(t(SLOT_NAMES[kind]), select); list.append(label);
        select.addEventListener('change', () => {
            const value = dungeons.slotValue(select.value), theme = { ...settings().theme };
            if (value) theme[kind] = value; else delete theme[kind];
            // An image that this project has not used yet becomes a floor.
            if (value?.assetId && !library.assetInfo(value.assetId)) { library.classify(value.assetId, 'floor'); commit(); }
            change({ theme });
        }, { signal });
    }
    field('variant').addEventListener('change', event => change({ variant: event.target.value }), { signal });
    field('waterPercent').addEventListener('change', event => {
        if (!event.target.checkValidity()) { event.target.value = settings().waterPercent ?? ''; return; }
        change({ waterPercent: event.target.value === '' ? null : Number(event.target.value) });
    }, { signal });
    field('seed').addEventListener('change', event => {
        const seed = event.target.value.trim();
        if (seed) change({ seed }); else event.target.value = settings().seed;
    }, { signal });
    $('[data-builder-terrain-reseed]').addEventListener('click', () => change({ seed: randomSeed() }), { signal });
    signal.addEventListener('abort', () => request?.abort(), { once: true });
    return { load, brush, render, update };
}
