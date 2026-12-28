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
function hexCorners(type) {
  if (flat(type)) return hexCorners("hex-vertical").map(({ x, y }) => ({ x: y, y: x })).reverse();
  const side = HEX_RADIUS / 2;
  return [[0, -HEX_RADIUS], [0.5, -side], [0.5, side], [0, HEX_RADIUS], [-0.5, side], [-0.5, -side]].map(([x, y]) => ({ x, y }));
}
var nearest = (point, places) => places.reduce((best, place) => Math.hypot(place.x - point.x, place.y - point.y) < Math.hypot(best.x - point.x, best.y - point.y) ? place : best);
var cornersAt = (type, hex) => {
  const center = hexCenter(type, hex);
  return hexCorners(type).map((corner) => ({ x: center.x + corner.x, y: center.y + corner.y }));
};
function snapPoint({ type, cell, x = 0, y = 0 }, point, to = "center") {
  const local = { x: (point.x - x) / cell, y: (point.y - y) / cell }, hex = isHex(type) && hexAt(type, local);
  const place = !hex ? { x: Math.round(local.x), y: Math.round(local.y) } : to === "corner" ? nearest(local, cornersAt(type, hex)) : hexCenter(type, hex);
  return { x: x + place.x * cell, y: y + place.y * cell };
}

// shared/config/i18n/text.js
var listeners = /* @__PURE__ */ new Set();
function notifyTextChange() {
  for (const listener of listeners)
    listener();
}
var currentLocale = () => "en";
var resolve = (source) => source;
function registerTextResolver(resolver, locale = () => "en") {
  resolve = resolver;
  currentLocale = locale;
  notifyTextChange();
  return () => {
    if (resolve === resolver) {
      resolve = (source) => source;
      currentLocale = () => "en";
      notifyTextChange();
    }
  };
}
function text(source, ...values) {
  return resolve(source).replace(/\{(\d+)\}/g, (match, index) => Number(index) < values.length ? String(values[Number(index)]) : match);
}
if (typeof window !== "undefined") {
  const apply = (detail) => registerTextResolver((source) => {
    const messages = detail.messages?.text ?? detail.messages ?? {};
    if (typeof messages[source] === "string") return messages[source];
    const translated = messages[source.trim()];
    return typeof translated === "string" ? source.replace(source.trim(), () => translated) : source;
  }, () => detail.id || "en");
  window.addEventListener("gravewright:locale", (event) => apply(event.detail));
  if (window.gravewrightLocale) apply(window.gravewrightLocale);
  else {
    const config = document.getElementById("gravewright-language");
    if (config) apply(JSON.parse(config.textContent));
  }
}

// features/walls/model/walls.js
var solid = { movement: "block", vision: "block", light: "block", sound: "block" };
var wallPresets = [
  { id: "normal", get name() {
    return text("Wall");
  }, color: "#d6b578", get description() {
    return text("Blocks movement, vision, light, and sound.");
  }, presentation: "normal", behavior: { ...solid } },
  { id: "secret", get name() {
    return text("Secret");
  }, color: "#b58ce0", get description() {
    return text("Hides what is behind it. Players can pass only after it is revealed to them.");
  }, presentation: "secret", behavior: { ...solid, movement: "pass", sound: "pass" } },
  { id: "elevation", get name() {
    return text("Elevation");
  }, color: "#d8a373", get description() {
    return text("Blocks only within the configured height range.");
  }, presentation: "normal", behavior: { ...solid }, vertical: { bottom: 0, top: 3 } },
  { id: "window", get name() {
    return text("Window");
  }, color: "#86d0e6", get description() {
    return text("Allows vision and light through; blocks tokens and attenuates sound.");
  }, presentation: "window", behavior: { movement: "block", vision: "pass", light: "pass", sound: "attenuate" } },
  { id: "bars", get name() {
    return text("Fence");
  }, color: "#a7bccb", get description() {
    return text("Blocks tokens; allows vision, light, and sound through.");
  }, presentation: "bars", behavior: { movement: "block", vision: "pass", light: "pass", sound: "pass" } },
  { id: "invisible", get name() {
    return text("Invisible barrier");
  }, color: "#8ab7ff", get description() {
    return text("Blocks movement only. Its marker is visible only to the GM.");
  }, presentation: "invisible", behavior: { movement: "block", vision: "pass", light: "pass", sound: "pass" } }
];
function wallPreset(w) {
  return wallPresets.find((p) => p.id === (w.vertical_bottom != null || w.vertical_top != null ? "elevation" : w.presentation ?? "normal")) ?? wallPresets[0];
}
function wallPayload(w) {
  return { kind: w.kind, x1: w.x1, y1: w.y1, x2: w.x2, y2: w.y2, presentation: w.presentation ?? "normal", behavior: { movement: w.movement_behavior ?? "block", vision: w.vision_behavior ?? "block", light: w.light_behavior ?? "block", sound: w.sound_behavior ?? "block" }, vertical: { bottom: w.vertical_bottom ?? null, top: w.vertical_top ?? null }, ...w.kind === "door" && Object.hasOwn(w, "rotationAnchor") ? { rotationAnchor: w.rotationAnchor } : {}, ...w.asset_id ? { asset_id: w.asset_id, thickness: w.thickness } : {}, ...w.blueprint ? { blueprint: structuredClone(w.blueprint), ...w.thickness !== void 0 ? { thickness: w.thickness } : {} } : {} };
}
function project(p, w) {
  const dx = w.x2 - w.x1, dy = w.y2 - w.y1, t = Math.max(0, Math.min(1, ((p.x - w.x1) * dx + (p.y - w.y1) * dy) / (dx * dx + dy * dy || 1)));
  return { x: w.x1 + t * dx, y: w.y1 + t * dy };
}
function hitWall(p, walls, tolerance) {
  return [...walls].reverse().find((w) => {
    const q = project(p, w);
    return Math.hypot(q.x - p.x, q.y - p.y) <= tolerance;
  });
}
function hitNode(p, walls, tolerance, exclude) {
  let best;
  for (const wall of walls)
    for (const endpoint of [1, 2]) {
      const x = wall[`x${endpoint}`], y = wall[`y${endpoint}`], distance = Math.hypot(p.x - x, p.y - y);
      if (exclude && Math.hypot(x - exclude.x, y - exclude.y) <= 1)
        continue;
      if (distance <= tolerance) {
        best = { wall, endpoint, x, y };
        tolerance = distance;
      }
    }
  return best;
}
function snap(p, walls, tolerance, grid, exclude) {
  const node = hitNode(p, walls, tolerance, exclude);
  return node ? { x: node.x, y: node.y } : grid ? snapPoint(grid, p, "corner") : p;
}
function enclosed(w, a, b) {
  return [1, 2].every((n) => w[`x${n}`] >= Math.min(a.x, b.x) && w[`x${n}`] <= Math.max(a.x, b.x) && w[`y${n}`] >= Math.min(a.y, b.y) && w[`y${n}`] <= Math.max(a.y, b.y));
}
export {
  enclosed,
  hitNode,
  hitWall,
  project,
  snap,
  wallPayload,
  wallPreset,
  wallPresets
};
