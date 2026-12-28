// ../static/gravewright_maps/hex-grid.js
var HEX_TYPES = Object.freeze(["hex-vertical", "hex-horizontal"]);
var GRID_TYPES = Object.freeze(["square", ...HEX_TYPES]);
var isHex = (type) => HEX_TYPES.includes(type);
var HEX_RADIUS = 1 / Math.sqrt(3);
var HEX_ROW = Math.sqrt(3) / 2;
var flat = (type) => type === "hex-horizontal";
var zero = (value) => value || 0;
function hexCenter(type, { q, r }) {
  if (flat(type)) {
    const { x, y } = hexCenter("hex-vertical", { q: r, r: q });
    return { x: y, y: x };
  }
  return { x: 0.5 + q + r / 2, y: HEX_RADIUS + r * HEX_ROW };
}
function hexAt(type, { x, y }) {
  if (flat(type)) {
    const { q: q2, r: r2 } = hexAt("hex-vertical", { x: y, y: x });
    return { q: r2, r: q2 };
  }
  const row = (y - HEX_RADIUS) / HEX_ROW, column = x - 0.5 - row / 2, third = -row - column;
  let q = Math.floor(column + 0.5), r = Math.floor(row + 0.5);
  const s = Math.floor(third + 0.5), dq = Math.abs(q - column), dr = Math.abs(r - row), ds = Math.abs(s - third);
  if (dq > dr && dq > ds) q = -r - s;
  else if (dr > ds) r = -q - s;
  return { q: zero(q), r: zero(r) };
}
function hexDistance(a, b) {
  const q = a.q - b.q, r = a.r - b.r;
  return (Math.abs(q) + Math.abs(r) + Math.abs(q + r)) / 2;
}

// calibration.js
var gwText = (text) => text;
var median = (values) => {
  const sorted = [...values].sort((a, b) => a - b), middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
};
function calculateCalibration(samples, type = "square") {
  if (samples.length !== 3 || samples.some((s) => Object.values(s).some((v) => !Number.isFinite(v)) || s.width < 1 || s.height < 1))
    throw new Error(gwText("Mark three complete cells."));
  if (isHex(type))
    return hexCalibration(samples, type);
  const roughSize = median(samples.flatMap((s) => [s.width, s.height]));
  const origin = samples[0], end = samples[2];
  const spanX = end.x + end.width - origin.x, spanY = end.y + end.height - origin.y;
  const columns = Math.round(spanX / roughSize), rows = Math.round(spanY / roughSize);
  if (columns < 2 || rows < 2)
    throw new Error(gwText("Mark the last cell below and to the right of the first."));
  if (samples.some((s) => Math.abs(s.width - roughSize) > roughSize * 0.35 || Math.abs(s.height - roughSize) > roughSize * 0.35))
    throw new Error(gwText("Mark a single cell of similar size at each step."));
  const size = wholePixels((spanX + spanY) / (columns + rows));
  return { size, offsetX: phase(origin.x, size, size), offsetY: phase(origin.y, size, size) };
}
var wholePixels = (size) => Math.abs(size - Math.round(size)) <= Math.max(0.08, size * 25e-4) ? Math.round(size) : size;
function phase(value, repeat, size) {
  const n = (value % repeat + repeat) % repeat;
  return Math.min(n, repeat - n) <= Math.max(0.75, size * 0.01) ? 0 : n;
}
function hexCalibration(samples, type) {
  const wide = type === "hex-horizontal", tall = 2 * HEX_RADIUS;
  const sizes = samples.flatMap((s) => wide ? [s.width / tall, s.height] : [s.width, s.height / tall]);
  const roughSize = median(sizes);
  if (sizes.some((size2) => Math.abs(size2 - roughSize) > roughSize * 0.35))
    throw new Error(gwText("Mark a single cell of similar size at each step."));
  const centers = samples.map((s) => ({ x: s.x + s.width / 2, y: s.y + s.height / 2 }));
  const base = hexCenter(type, { q: 0, r: 0 });
  const find = (size2) => centers.map((c) => hexAt(type, { x: (c.x - centers[0].x) / size2 + base.x, y: (c.y - centers[0].y) / size2 + base.y }));
  const fit = (cells2) => {
    const places = cells2.map((cell) => hexCenter(type, cell));
    const mean = (rows, axis) => rows.reduce((total, row) => total + row[axis], 0) / rows.length;
    const place2 = { x: mean(places, "x"), y: mean(places, "y") }, center2 = { x: mean(centers, "x"), y: mean(centers, "y") };
    let shared = 0, spread = 0;
    for (const [index, p] of places.entries()) {
      shared += (centers[index].x - center2.x) * (p.x - place2.x) + (centers[index].y - center2.y) * (p.y - place2.y);
      spread += (p.x - place2.x) ** 2 + (p.y - place2.y) ** 2;
    }
    return { size: shared / spread, center: center2, place: place2 };
  };
  const cells = find(roughSize);
  if (hexDistance(cells[0], cells[2]) < 2)
    throw new Error(gwText("Mark the last cell farther from the first."));
  const { size: fitted, center, place } = fit(find(fit(cells).size));
  const size = wholePixels(fitted), across = 2 * HEX_ROW;
  return {
    size,
    offsetX: phase(center.x - place.x * size, wide ? across * size : size, size),
    offsetY: phase(center.y - place.y * size, wide ? size : across * size, size)
  };
}
function calibrationSettings(value, imageScale) {
  if (!Number.isFinite(imageScale) || imageScale <= 0)
    throw new Error(gwText("Invalid image scale."));
  return { gridSize: Number((value.size / imageScale).toFixed(4)), gridOffsetX: Number((value.offsetX / imageScale).toFixed(3)), gridOffsetY: Number((value.offsetY / imageScale).toFixed(3)), gridVisible: true };
}
export {
  calculateCalibration,
  calibrationSettings
};
