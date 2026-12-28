import { HEX_RADIUS, HEX_ROW, hexAt, hexCenter, hexDistance, isHex } from '../static/gravewright_maps/hex-grid.js';
const gwText = (text) => text;
const median = (values) => { const sorted = [...values].sort((a, b) => a - b), middle = Math.floor(sorted.length / 2); return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2; };
/** Three printed cells, spread from the upper left to the lower right (legacy mapper). */
export function calculateCalibration(samples, type = 'square') {
    if (samples.length !== 3 || samples.some(s => Object.values(s).some(v => !Number.isFinite(v)) || s.width < 1 || s.height < 1))
        throw new Error(gwText('Mark three complete cells.'));
    if (isHex(type))
        return hexCalibration(samples, type);
    const roughSize = median(samples.flatMap(s => [s.width, s.height]));
    const origin = samples[0], end = samples[2];
    const spanX = end.x + end.width - origin.x, spanY = end.y + end.height - origin.y;
    const columns = Math.round(spanX / roughSize), rows = Math.round(spanY / roughSize);
    if (columns < 2 || rows < 2)
        throw new Error(gwText('Mark the last cell below and to the right of the first.'));
    if (samples.some(s => Math.abs(s.width - roughSize) > roughSize * .35 || Math.abs(s.height - roughSize) > roughSize * .35))
        throw new Error(gwText('Mark a single cell of similar size at each step.'));
    const size = wholePixels((spanX + spanY) / (columns + rows));
    return { size, offsetX: phase(origin.x, size, size), offsetY: phase(origin.y, size, size) };
}
/** A size this close to a whole number of pixels was drawn with that number. */
const wholePixels = size => Math.abs(size - Math.round(size)) <= Math.max(.08, size * .0025) ? Math.round(size) : size;
/** Where the first cell starts, from any cell of a grid that repeats at this distance. */
function phase(value, repeat, size) {
    const n = ((value % repeat) + repeat) % repeat;
    return Math.min(n, repeat - n) <= Math.max(.75, size * .01) ? 0 : n;
}
/** Fit the grid through the centers of three printed hexagons, wherever they are. */
function hexCalibration(samples, type) {
    const wide = type === 'hex-horizontal', tall = 2 * HEX_RADIUS;
    const sizes = samples.flatMap(s => wide ? [s.width / tall, s.height] : [s.width, s.height / tall]);
    const roughSize = median(sizes);
    if (sizes.some(size => Math.abs(size - roughSize) > roughSize * .35))
        throw new Error(gwText('Mark a single cell of similar size at each step.'));
    const centers = samples.map(s => ({ x: s.x + s.width / 2, y: s.y + s.height / 2 }));
    const base = hexCenter(type, { q: 0, r: 0 });
    // The first mark is hexagon 0, 0; the others fall some whole number of hexagons away.
    const find = size => centers.map(c => hexAt(type, { x: (c.x - centers[0].x) / size + base.x, y: (c.y - centers[0].y) / size + base.y }));
    const fit = cells => {
        const places = cells.map(cell => hexCenter(type, cell));
        const mean = (rows, axis) => rows.reduce((total, row) => total + row[axis], 0) / rows.length;
        const place = { x: mean(places, 'x'), y: mean(places, 'y') }, center = { x: mean(centers, 'x'), y: mean(centers, 'y') };
        let shared = 0, spread = 0;
        for (const [index, p] of places.entries()) {
            shared += (centers[index].x - center.x) * (p.x - place.x) + (centers[index].y - center.y) * (p.y - place.y);
            spread += (p.x - place.x) ** 2 + (p.y - place.y) ** 2;
        }
        return { size: shared / spread, center, place };
    };
    const cells = find(roughSize);
    if (hexDistance(cells[0], cells[2]) < 2)
        throw new Error(gwText('Mark the last cell farther from the first.'));
    // Marks far apart correct the size, and the corrected size settles which hexagons they are.
    const { size: fitted, center, place } = fit(find(fit(cells).size));
    const size = wholePixels(fitted), across = 2 * HEX_ROW;
    return { size, offsetX: phase(center.x - place.x * size, wide ? across * size : size, size),
        offsetY: phase(center.y - place.y * size, wide ? size : across * size, size) };
}
export function calibrationSettings(value, imageScale) {
    if (!Number.isFinite(imageScale) || imageScale <= 0)
        throw new Error(gwText('Invalid image scale.'));
    return { gridSize: Number((value.size / imageScale).toFixed(4)), gridOffsetX: Number((value.offsetX / imageScale).toFixed(3)), gridOffsetY: Number((value.offsetY / imageScale).toFixed(3)), gridVisible: true };
}
