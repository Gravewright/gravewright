import { hexPlace, hexSteps, isHex } from "../../../../static/gravewright_maps/hex-grid.js";
export function hitToken(point, tokens, cell) { return [...tokens].reverse().find(t => point.x >= t.gridX * cell && point.x <= (t.gridX + t.cells) * cell && point.y >= t.gridY * cell && point.y <= (t.gridY + (t.heightCells ?? t.cells)) * cell); }
export function inMarquee(token, a, b, cell) { const x = (token.gridX + token.cells / 2) * cell, y = (token.gridY + (token.heightCells ?? token.cells) / 2) * cell; return x >= Math.min(a.x, b.x) && x <= Math.max(a.x, b.x) && y >= Math.min(a.y, b.y) && y <= Math.max(a.y, b.y); }
/** Where a displaced token rests; `grid` asks for the closest place of a grid of that type. */
export function position(token, delta, cell, width, height, grid, type = 'square') {
    if (grid && isHex(type)) {
        const place = hexPlace(type, token.cells, { x: token.gridX + delta.x / cell, y: token.gridY + delta.y / cell }, width / cell, height / cell);
        return { gridX: place.x, gridY: place.y };
    }
    return { gridX: Math.max(0, Math.min(Math.max(0, width / cell - token.cells), grid ? Math.round(token.gridX + delta.x / cell) : token.gridX + delta.x / cell)), gridY: Math.max(0, Math.min(Math.max(0, height / cell - (token.heightCells ?? token.cells)), grid ? Math.round(token.gridY + delta.y / cell) : token.gridY + delta.y / cell)) };
}
/** One keyboard step for a group. Undefined when a hexagonal step would leave the map. */
export function arrowStep(tokens, step, cell, width, height, type = 'square') {
    if (!isHex(type))
        return tokens.map(t => ({ ...t, ...position(t, { x: step.x * cell, y: step.y * cell }, cell, width, height, false) }));
    const first = tokens[0], columns = width / cell, rows = height / cell;
    if (!first) return [];
    for (const { x, y } of hexSteps(type, { x: first.gridX + first.cells / 2, y: first.gridY + (first.heightCells ?? first.cells) / 2 }, step)) {
        const moved = tokens.map(t => {
            const free = { x: t.gridX + x, y: t.gridY + y }, place = hexPlace(type, t.cells, free, columns, rows);
            // A token already on the grid stays exactly on it after many steps.
            const at = Math.hypot(place.x - free.x, place.y - free.y) < 1e-3 ? place : free;
            return { ...t, gridX: at.x, gridY: at.y };
        });
        if (moved.every(t => t.gridX >= 0 && t.gridY >= 0 && t.gridX + t.cells <= columns && t.gridY + (t.heightCells ?? t.cells) <= rows))
            return moved;
    }
}
/** Same constant-elevation segment test as the authoritative server. */
export function movementBlocked(token, to, walls, cell) {
    if (token.gridX === to.gridX && token.gridY === to.gridY)
        return false;
    const a = { x: (token.gridX + token.cells / 2) * cell, y: (token.gridY + (token.heightCells ?? token.cells) / 2) * cell }, b = { x: (to.gridX + token.cells / 2) * cell, y: (to.gridY + (token.heightCells ?? token.cells) / 2) * cell }, rx = b.x - a.x, ry = b.y - a.y;
    return walls.some(w => {
        if (w.movement_behavior === 'pass' || (w.kind === 'door' && w.door_state === 'open') || (w.vertical_bottom != null && (token.elevation ?? 0) < w.vertical_bottom) || (w.vertical_top != null && (token.elevation ?? 0) > w.vertical_top))
            return false;
        const sx = w.x2 - w.x1, sy = w.y2 - w.y1, den = rx * sy - ry * sx;
        if (Math.abs(den) < 1e-9)
            return false;
        const qx = w.x1 - a.x, qy = w.y1 - a.y, t = (qx * sy - qy * sx) / den, u = (qx * ry - qy * rx) / den;
        return t >= 0 && t <= 1 && u >= 0 && u <= 1;
    });
}
