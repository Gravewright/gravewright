// The browser draws sight; the server decides which tokens it sends. This file
// turns the browser's own polygons into the scenarios the Python tests must match.
// After an intended change of the board's rule: UPDATE_TOKEN_SIGHT=1 node --test <this file>
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { test } from 'node:test';
const model = '../../gravewright/maps/static/gravewright_maps/runtime/widgets/game-board/model';
const { visibilityPolygon } = await import(`${model}/visibility-polygon.js`);
const { lightRadius, lightWalls } = await import(`${model}/light-polygons.js`);
const { effectLights } = await import(`${model}/effect-lighting.js`);
const { sceneDarkness } = await import(`${model}/scene-darkness.js`);
const fixture = new URL('../fixtures/token-sight.json', import.meta.url);

let seed = 20261225;
const random = () => {
    seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const between = (a, b) => Math.round((a + random() * (b - a)) * 10) / 10;
const wall = (x1, y1, x2, y2, more = {}) => ({ x1, y1, x2, y2, ...more });
const light = (x, y, more = {}) => ({ x, y, elevation: 0, bright_radius: 2, dim_radius: 5, intensity: 1, angle: 360,
    rotation: 0, enabled: true, provides_vision: true, ...more });
const shader = (x, y, more = {}) => ({ id: 's', x, y, radius: 4, enabled: true, light_emission: .5, provides_vision: true, ...more });
const eye = (x, y, range = 0, elevation = 0) => ({ x, y, range, elevation });
const line = [[4, 4], [10, 4], [4.6, 9], [12, 12], [7, 5.5], [1, 1], [9, 4.45], [5.5, 4]].map(([x, y]) => [x, y, 1]);
const base = { cell: 70, width: 1400, height: 1400, lighting: { mode: 'dynamic', darkness: 1, lights_out: true },
    walls: [], lights: [], shaders: [], observers: [eye(245, 315)], targets: line };
const scenes = {
    open: {}, range: { observers: [eye(245, 315, 4)] },
    wall: { walls: [wall(420, 0, 420, 1400)] },
    'wall end': { walls: [wall(420, 0, 420, 330)] },
    'closed door': { walls: [wall(420, 0, 420, 280), wall(420, 280, 420, 350, { kind: 'door' }), wall(420, 350, 420, 1400)] },
    'open door': { walls: [wall(420, 0, 420, 280), wall(420, 280, 420, 350, { kind: 'door', door_state: 'open' }), wall(420, 350, 420, 1400)] },
    window: { walls: [wall(420, 0, 420, 1400, { vision_behavior: 'pass', blocks_sight: 0 })] },
    'sealed room': { walls: [wall(630, 210, 840, 210), wall(840, 210, 840, 420), wall(840, 420, 630, 420), wall(630, 420, 630, 210)] },
    'corner of two walls': { walls: [wall(420, 0, 420, 315), wall(420, 315, 420, 1400)] },
    'low wall below': { walls: [wall(420, 0, 420, 1400, { vertical_bottom: 0, vertical_top: 3 })], observers: [eye(245, 315, 0, 5)] },
    'low wall level': { walls: [wall(420, 0, 420, 1400, { vertical_bottom: 0, vertical_top: 3 })], observers: [eye(245, 315, 0, 3)] },
    'partial darkness ignores range': { lighting: { mode: 'dynamic', darkness: .6, lights_out: true }, observers: [eye(245, 315, 2)], walls: [wall(700, 0, 700, 1400)] },
    'no observer': { observers: [] },
    'shared light': { observers: [], lights: [light(735, 315)] },
    'plain light': { observers: [], lights: [light(735, 315, { provides_vision: false })] },
    'light off': { observers: [], lights: [light(735, 315, { enabled: false })] },
    'light without intensity': { observers: [], lights: [light(735, 315, { intensity: 0 })] },
    'light behind wall': { observers: [], lights: [light(735, 315)], walls: [wall(665, 0, 665, 1400)] },
    'light through window': { observers: [], lights: [light(735, 315)], walls: [wall(665, 0, 665, 1400, { light_behavior: 'pass', blocks_light: 0 })] },
    'unlimited light': { observers: [], lights: [light(735, 315, { dim_radius: 0 })] },
    'light cone': { observers: [], lights: [light(560, 315, { angle: 60, rotation: 0, dim_radius: 9 })] },
    'light cone turned': { observers: [], lights: [light(560, 315, { angle: 90, rotation: 170, dim_radius: 9 })] },
    'shader glow': { observers: [], shaders: [shader(735, 315)] },
    'shader without radius': { observers: [], shaders: [shader(735, 315, { radius: 0 })], walls: [wall(420, 0, 420, 1400)] },
    'two observers': { observers: [eye(105, 105, 3), eye(875, 875, 5)], walls: [wall(420, 0, 420, 1400)] },
    'observer on a wall': { observers: [eye(420, 315)], walls: [wall(420, 0, 420, 1400)] },
};
for (let i = 0; i < 32; i++) {
    const count = [6, 25, 80, 160][i % 4];
    scenes[`random ${i}`] = {
        walls: Array.from({ length: count }, () => {
            const x = between(0, 1400), y = between(0, 1400), long = i % 3 ? 160 : 500;
            const flat = random() < .5, end = between(-long, long);
            return wall(x, y, flat ? x + end : i % 2 ? x : x + between(-long, long), flat ? (i % 2 ? y : y + between(-long, long)) : y + end,
                { ...(random() < .1 ? { vision_behavior: 'pass', blocks_sight: 0 } : {}), ...(random() < .1 ? { kind: 'door', door_state: 'open' } : {}),
                    ...(random() < .1 ? { vertical_bottom: 0, vertical_top: 2 } : {}) });
        }),
        observers: Array.from({ length: 1 + i % 3 }, () => eye(between(50, 1350), between(50, 1350), [0, 4, 9][Math.floor(random() * 3)], [0, 3][Math.floor(random() * 2)])),
        lights: i % 5 ? [] : [light(between(50, 1350), between(50, 1350), { angle: i % 2 ? 360 : 120, rotation: between(0, 360) })],
        targets: Array.from({ length: 30 }, () => [between(0, 18), between(0, 18), [1, 1, 2, .5][Math.floor(random() * 4)]]),
    };
}

/** Uncovered area of a square, in square pixels, from the painted fan. */
function area(source, points, closed, [left, top, side]) {
    const edges = [p => p[0] - left, p => left + side - p[0], p => p[1] - top, p => top + side - p[1]];
    let total = 0;
    for (let i = 0; i < points.length - (closed ? 1 : 0); i++) {
        const next = points[(i + 1) % points.length];
        let shape = [[source.x, source.y], [points[i].x, points[i].y], [next.x, next.y]];
        for (const inside of edges) {
            const cut = [];
            shape.forEach((p, at) => {
                const q = shape[(at + 1) % shape.length], a = inside(p), b = inside(q);
                if (a >= 0) cut.push(p);
                if ((a >= 0) !== (b >= 0)) cut.push([p[0] + (q[0] - p[0]) * a / (a - b), p[1] + (q[1] - p[1]) * a / (a - b)]);
            });
            shape = cut;
            if (!shape.length) break;
        }
        total += Math.abs(shape.reduce((sum, p, at) => { const q = shape[(at + 1) % shape.length]; return sum + p[0] * q[1] - p[1] * q[0]; }, 0)) / 2;
    }
    return total;
}
function expected(scene) {
    const { cell, width, height, walls } = scene, darkness = sceneDarkness(scene.lighting);
    const far = Math.hypot(width, height) * 2;
    const fans = scene.observers.map(o => [o, visibilityPolygon(o, darkness === 1 && o.range > 0 ? o.range * cell : far, walls), false]);
    for (const row of effectLights({ particles: [], ...scene }, cell, width, height)) {
        if (row.provides_vision !== true || !row.enabled || !(row.intensity > 0)) continue;
        fans.push([row, visibilityPolygon(row, lightRadius(row, cell, width, height), lightWalls(walls)), row.angle < 360]);
    }
    return scene.targets.map(([x, y, size]) => Math.round(Math.max(0, ...fans.map(([source, points, closed]) =>
        area(source, points, closed, [x * cell, y * cell, size * cell])))));
}
test('server sight scenarios match what the browser uncovers', () => {
    const rows = Object.entries(scenes).map(([name, more]) => { const scene = { ...base, ...more }; return { name, ...scene, areas: expected(scene) }; });
    const text = JSON.stringify(rows, null, 0).replaceAll('},{"name"', '},\n{"name"') + '\n';
    if (process.env.UPDATE_TOKEN_SIGHT) writeFileSync(fixture, text);
    assert.equal(readFileSync(fixture, 'utf8'), text);
});
