import { hexAt, hexDistance, hexLength, isHex } from '../../../../static/gravewright_maps/hex-grid.js';
import { formatNumber, text as gwText } from "../../../shared/config/i18n/text.js";
export const unitsPerPixel = (cell, value) => (Number.isFinite(value) && value > 0 ? value : 1) / (Number.isFinite(cell) && cell > 0 ? cell : 70);
export function measureHandles(m) {
    const end = m.points?.at(-1) ?? { x: m.length, y: m.kind === 'rect' ? m.width : 0 };
    const handles = [{ id: 'end', ...end }];
    if (m.kind === 'wide-cone') handles.push({ id: 'width', x: m.length - m.width / 2, y: m.width / 2 });
    if (m.kind === 'cone') handles.push({ id: 'spread', x: m.length, y: m.length * Math.tan(m.angle * Math.PI / 360) });
    return handles;
}

// Handles are rendered in the measurement's rotated local coordinate space.
/** Shift turns by 45 degrees; hexagonal grids by 30, toward sides and corners. */
const turn = (angle, step) => Math.round(angle / step) * step;
export function resizeMeasure(m, end, handle = 'end', constrain = false, step = 45) {
    const radians = m.direction * Math.PI / 180;
    const dx = end.x - m.origin.x, dy = end.y - m.origin.y;
    let x = dx * Math.cos(radians) + dy * Math.sin(radians);
    let y = dy * Math.cos(radians) - dx * Math.sin(radians);
    if (handle === 'width') return { ...m, width: Math.min(m.length * .98, Math.max(1, Math.abs(y) * 2)) };
    if (handle === 'spread') return { ...m, angle: Math.max(5, Math.min(170, Math.atan2(Math.abs(y), m.length) * 360 / Math.PI)) };
    if (m.points) {
        const anchor = m.points.at(-2) ?? { x: 0, y: 0 };
        if (constrain) {
            const angle = turn(Math.atan2(y - anchor.y, x - anchor.x), step * Math.PI / 180);
            const length = Math.hypot(x - anchor.x, y - anchor.y);
            x = anchor.x + Math.cos(angle) * length; y = anchor.y + Math.sin(angle) * length;
        }
        const points = [...m.points.slice(0, -1), { x, y }];
        const length = points.slice(1).reduce((total, p, i) => total + Math.hypot(p.x - points[i].x, p.y - points[i].y), 0);
        return { ...m, points, length };
    }
    if (m.kind === 'rect') {
        const length = Math.max(1, x), width = Math.max(1, y);
        return { ...m, length: constrain ? Math.max(length, width) : length, width: constrain ? Math.max(length, width) : width };
    }
    const length = Math.max(1, Math.hypot(dx, dy));
    let direction = Math.atan2(dy, dx) * 180 / Math.PI;
    if (constrain) direction = turn(direction, step);
    return { ...m, length, direction, width: m.kind === 'wide-cone' ? m.width * length / m.length : m.width };
}

export function dragMeasure(seed, end, constrain = false, step = 45) {
    if (seed.kind === 'line' && seed.points) {
        const anchor = seed.points.at(-1);
        let dx = end.x - seed.origin.x - anchor.x, dy = end.y - seed.origin.y - anchor.y;
        const distance = Math.hypot(dx, dy);
        if (constrain) {
            const angle = turn(Math.atan2(dy, dx), step * Math.PI / 180);
            dx = Math.cos(angle) * distance;
            dy = Math.sin(angle) * distance;
        }
        const points = [...seed.points, { x: anchor.x + dx, y: anchor.y + dy }];
        const length = points.slice(1).reduce((total, p, i) => total + Math.hypot(p.x - points[i].x, p.y - points[i].y), 0);
        return { ...seed, points, length, direction: 0 };
    }
    let dx = end.x - seed.origin.x, dy = end.y - seed.origin.y;
    if (seed.kind === 'rect') {
        if (constrain) {
            const n = Math.max(Math.abs(dx), Math.abs(dy));
            dx = Math.sign(dx || 1) * n;
            dy = Math.sign(dy || 1) * n;
        }
        return { ...seed, origin: { x: seed.origin.x + Math.min(0, dx), y: seed.origin.y + Math.min(0, dy) }, length: Math.abs(dx), width: Math.abs(dy), direction: 0 };
    }
    let direction = Math.atan2(dy, dx) * 180 / Math.PI;
    if (constrain)
        direction = turn(direction, step);
    const length = Math.hypot(dx, dy);
    return { ...seed, length, direction, width: seed.kind === 'wide-cone' ? length / 3 : seed.width };
}
export function measurePath(m) {
    const l = Math.max(.01, m.length), w = Math.max(.01, m.width);
    if (m.kind === 'line')
        return m.points ? m.points.map((p, i) => `${i ? 'L' : 'M'}${p.x} ${p.y}`).join('') : `M0 0H${l}`;
    if (m.kind === 'circle')
        return `M${-l} 0a${l} ${l} 0 1 0 ${2 * l} 0a${l} ${l} 0 1 0 ${-2 * l} 0`;
    if (m.kind === 'rect')
        return `M0 0H${l}V${w}H0Z`;
    if (m.kind === 'cone') {
        const half = l * Math.tan(m.angle * Math.PI / 360);
        return `M0 0L${l} ${-half}V${half}Z`;
    }
    // Tangents from the origin to a circular cap: a rounded template, not a circular sector.
    const r = Math.min(w / 2, l * .49), c = l - r, tx = c - r * r / c, ty = r * Math.sqrt(Math.max(0, 1 - r * r / (c * c)));
    return `M0 0L${tx} ${-ty}A${r} ${r} 0 1 1 ${tx} ${ty}Z`;
}
export function area(m) {
    if (m.kind === 'line')
        return 0;
    if (m.kind === 'circle')
        return Math.PI * m.length * m.length;
    if (m.kind === 'rect')
        return m.length * m.width;
    if (m.kind === 'cone')
        return m.length * m.length * Math.tan(m.angle * Math.PI / 360);
    const r = Math.min(m.width / 2, m.length * .49), c = m.length - r;
    if (c <= 0)
        return 0;
    const alpha = Math.acos(-r / c), ty = r * Math.sqrt(Math.max(0, 1 - r * r / (c * c)));
    return c * ty + r * r * alpha;
}
/** Points of a line on the map, with its rotation. */
function linePoints(m) {
    const radians = m.direction * Math.PI / 180, cos = Math.cos(radians), sin = Math.sin(radians);
    return (m.points ?? [{ x: 0, y: 0 }, { x: m.length, y: 0 }]).map(p => ({ x: m.origin.x + p.x * cos - p.y * sin, y: m.origin.y + p.x * sin + p.y * cos }));
}
/** Hexagons from the first to the last point of a line, or undefined for anything else. */
export function hexLine(m, grid) {
    if (m.kind !== 'line' || !isHex(grid?.type)) return;
    const hexes = linePoints(m).map(p => hexAt(grid.type, { x: (p.x - (grid.x ?? 0)) / grid.cell, y: (p.y - (grid.y ?? 0)) / grid.cell }));
    return hexes.slice(1).reduce((total, hex, i) => total + hexDistance(hexes[i], hex), 0);
}
/** Length for the exact field: along a line, the hexagons its direction crosses. */
export function exactLength(m, grid) {
    if (m.kind !== 'line' || !isHex(grid?.type)) return m.length;
    const points = linePoints(m);
    return points.slice(1).reduce((total, p, i) => total + hexLength(grid.type, p.x - points[i].x, p.y - points[i].y), 0);
}
export function summary(m, factor, unit, grid) {
    const n = formatNumber;
    const length = m.length * factor, width = m.width * factor, measure = (v) => `${n(v)} ${unit}`.trim();
    if (m.kind === 'line')
        return measure(isHex(grid?.type) ? hexLine(m, grid) * grid.cell * factor : length);
    if (m.kind === 'circle')
        return `R ${measure(length)} · Ø ${measure(length * 2)} · ${n(area(m) * factor * factor)} ${unit}²`;
    if (m.kind === 'rect')
        return `${measure(length)} × ${measure(width)} · ${n(area(m) * factor * factor)} ${unit}²`;
    return `${measure(length)} · ${m.kind === 'cone' ? `${n(m.angle)}°` : `${gwText('width')} ${measure(width)}`} · ${n(area(m) * factor * factor)} ${unit}²`;
}
