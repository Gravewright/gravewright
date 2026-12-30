// shared/config/i18n/text.js
var listeners = /* @__PURE__ */ new Set();
function notifyTextChange() {
  for (const listener of listeners)
    listener();
}
var currentLocale = () => "en";
var formats = /* @__PURE__ */ new Map();
function formatNumber(value) {
  const locale = currentLocale();
  let format = formats.get(locale);
  if (!format) {
    format = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 });
    formats.set(locale, format);
  }
  return format.format(value);
}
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
function hexLength(type, x, y) {
  if (flat(type)) return hexLength("hex-vertical", y, x);
  const r = y / HEX_ROW, q = x - r / 2;
  return Math.max(Math.abs(q), Math.abs(r), Math.abs(q + r));
}
function hexCorners(type) {
  if (flat(type)) return hexCorners("hex-vertical").map(({ x, y }) => ({ x: y, y: x })).reverse();
  const side = HEX_RADIUS / 2;
  return [[0, -HEX_RADIUS], [0.5, -side], [0.5, side], [0, HEX_RADIUS], [-0.5, side], [-0.5, -side]].map(([x, y]) => ({ x, y }));
}
var cornersAt = (type, hex) => {
  const center = hexCenter(type, hex);
  return hexCorners(type).map((corner) => ({ x: center.x + corner.x, y: center.y + corner.y }));
};
var settle = (value) => Math.round(value * 1e6) / 1e6;
function hexPlace(type, size, { x, y }, width, height) {
  const room = { x: Math.max(0, width - size), y: Math.max(0, height - size) }, half = size / 2;
  const free = { x: Math.min(room.x, Math.max(0, x)), y: Math.min(room.y, Math.max(0, y)) };
  const middle = hexAt(type, { x: free.x + half, y: free.y + half }), even = Math.floor(size + 0.5) % 2 === 0;
  let best, distance = Infinity;
  for (let q = -2; q <= 2; q++) for (let r = -2; r <= 2; r++) {
    const hex = { q: middle.q + q, r: middle.r + r };
    for (const place of even ? cornersAt(type, hex) : [hexCenter(type, hex)]) {
      const left = settle(place.x - half), top = settle(place.y - half), away = Math.hypot(left - free.x, top - free.y);
      if (left < 0 || top < 0 || left > room.x || top > room.y || away >= distance - 1e-6) continue;
      best = { x: left, y: top };
      distance = away;
    }
  }
  return best ?? free;
}
function hexSteps(type, center, { x, y }) {
  if (flat(type)) return hexSteps("hex-vertical", { x: center.y, y: center.x }, { x: y, y: x }).map((step) => ({ x: step.y, y: step.x }));
  if (!x && !y) return [];
  if (!y) return [{ x, y: 0 }];
  if (x) return [{ x: x / 2, y: y * HEX_ROW }];
  const side = Math.floor((center.y - HEX_RADIUS) / HEX_ROW + 0.5) & 1 ? -0.5 : 0.5;
  return [{ x: side, y: y * HEX_ROW }, { x: -side, y: y * HEX_ROW }];
}

// features/tokens/model/token-interaction.js
function hitToken(point, tokens, cell) {
  return [...tokens].reverse().find((t) => point.x >= t.gridX * cell && point.x <= (t.gridX + t.cells) * cell && point.y >= t.gridY * cell && point.y <= (t.gridY + (t.heightCells ?? t.cells)) * cell);
}
function inMarquee(token, a, b, cell) {
  const x = (token.gridX + token.cells / 2) * cell, y = (token.gridY + (token.heightCells ?? token.cells) / 2) * cell;
  return x >= Math.min(a.x, b.x) && x <= Math.max(a.x, b.x) && y >= Math.min(a.y, b.y) && y <= Math.max(a.y, b.y);
}
function position(token, delta, cell, width, height, grid, type = "square") {
  if (grid && isHex(type)) {
    const place = hexPlace(type, token.cells, { x: token.gridX + delta.x / cell, y: token.gridY + delta.y / cell }, width / cell, height / cell);
    return { gridX: place.x, gridY: place.y };
  }
  return { gridX: Math.max(0, Math.min(Math.max(0, width / cell - token.cells), grid ? Math.round(token.gridX + delta.x / cell) : token.gridX + delta.x / cell)), gridY: Math.max(0, Math.min(Math.max(0, height / cell - (token.heightCells ?? token.cells)), grid ? Math.round(token.gridY + delta.y / cell) : token.gridY + delta.y / cell)) };
}
function arrowStep(tokens, step, cell, width, height, type = "square") {
  if (!isHex(type))
    return tokens.map((t) => ({ ...t, ...position(t, { x: step.x * cell, y: step.y * cell }, cell, width, height, false) }));
  const first = tokens[0], columns = width / cell, rows = height / cell;
  if (!first) return [];
  for (const { x, y } of hexSteps(type, { x: first.gridX + first.cells / 2, y: first.gridY + (first.heightCells ?? first.cells) / 2 }, step)) {
    const moved = tokens.map((t) => {
      const free = { x: t.gridX + x, y: t.gridY + y }, place = hexPlace(type, t.cells, free, columns, rows);
      const at = Math.hypot(place.x - free.x, place.y - free.y) < 1e-3 ? place : free;
      return { ...t, gridX: at.x, gridY: at.y };
    });
    if (moved.every((t) => t.gridX >= 0 && t.gridY >= 0 && t.gridX + t.cells <= columns && t.gridY + (t.heightCells ?? t.cells) <= rows))
      return moved;
  }
}
function movementBlocked(token, to, walls, cell) {
  if (token.gridX === to.gridX && token.gridY === to.gridY)
    return false;
  const a = { x: (token.gridX + token.cells / 2) * cell, y: (token.gridY + (token.heightCells ?? token.cells) / 2) * cell }, b = { x: (to.gridX + token.cells / 2) * cell, y: (to.gridY + (token.heightCells ?? token.cells) / 2) * cell }, rx = b.x - a.x, ry = b.y - a.y;
  return walls.some((w) => {
    if (w.movement_behavior === "pass" || w.kind === "door" && w.door_state === "open" || w.vertical_bottom != null && (token.elevation ?? 0) < w.vertical_bottom || w.vertical_top != null && (token.elevation ?? 0) > w.vertical_top)
      return false;
    const sx = w.x2 - w.x1, sy = w.y2 - w.y1, den = rx * sy - ry * sx;
    if (Math.abs(den) < 1e-9)
      return false;
    const qx = w.x1 - a.x, qy = w.y1 - a.y, t = (qx * sy - qy * sx) / den, u = (qx * ry - qy * rx) / den;
    return t >= 0 && t <= 1 && u >= 0 && u <= 1;
  });
}

// features/tokens/model/token-vision.js
function distancePerCell(value) {
  return Number.isFinite(value) && value > 0 ? value : 1;
}

// features/tokens/model/token-route.js
function routeMeasurements(route, measureValue, type = "square") {
  const scale = distancePerCell(measureValue);
  const segments = route.slice(1).map((step, index) => {
    const from = route[index][0], to = step[0];
    return {
      distance: (isHex(type) ? Math.round(hexLength(type, to.gridX - from.gridX, to.gridY - from.gridY)) : Math.hypot(to.gridX - from.gridX, to.gridY - from.gridY)) * scale,
      x: (from.gridX + from.cells / 2 + to.gridX + to.cells / 2) / 2,
      y: (from.gridY + (from.heightCells ?? from.cells) / 2 + to.gridY + (to.heightCells ?? to.cells) / 2) / 2
    };
  });
  return { segments, total: segments.reduce((sum, segment) => sum + segment.distance, 0) };
}
var ROUTE_CELLS_PER_SECOND = 4;
var MAX_ROUTE_POINTS = 64;
function routeLengths(route) {
  return route.slice(1).map((step, index) => Math.max(0, ...step.map((token, i) => {
    const previous = route[index][i];
    return Math.hypot(token.gridX - previous.gridX, token.gridY - previous.gridY);
  })));
}
function routePosition(route, lengths, distance) {
  let segment = 0, remaining = Math.max(0, distance);
  while (segment < lengths.length && remaining >= lengths[segment]) {
    remaining -= lengths[segment];
    segment++;
  }
  if (segment >= lengths.length)
    return { tokens: route.at(-1) ?? [], passed: lengths.length, done: true };
  const from = route[segment], to = route[segment + 1], t = lengths[segment] > 0 ? remaining / lengths[segment] : 1;
  return { tokens: to.map((token, i) => ({ ...token, gridX: from[i].gridX + (token.gridX - from[i].gridX) * t, gridY: from[i].gridY + (token.gridY - from[i].gridY) * t })), passed: segment, done: false };
}

// features/tokens/model/token-pathfinding.js
var SQUARE_STEPS = [-1, 0, 1].flatMap((x) => [-1, 0, 1].map((y) => [x, y])).filter(([x, y]) => x || y);
var HEX_STEPS = [[1, 0], [-1, 0], [0.5, HEX_ROW], [-0.5, HEX_ROW], [0.5, -HEX_ROW], [-0.5, -HEX_ROW]];
var movement = (type) => !isHex(type) ? { steps: SQUARE_STEPS, reach: Math.SQRT2, cost: Math.hypot } : { steps: type === "hex-vertical" ? HEX_STEPS : HEX_STEPS.map(([x, y]) => [y, x]), reach: 1 + 1e-4, cost: (x, y) => hexLength(type, x, y) };
function suggestTokenRoute(route, walls, cell, width, height, limits = {}, type = "square") {
  if (route.length < 2 || !(cell > 0) || !Number.isFinite(width + height + cell))
    return;
  const first = route[0], last = route.at(-1);
  if (!first.length || first.length !== last.length)
    return;
  const anchor = first[0], dx = last[0].gridX - anchor.gridX, dy = last[0].gridY - anchor.gridY;
  if (first.some((t, i) => t.id !== last[i].id || Math.abs(last[i].gridX - t.gridX - dx) > 1e-7 || Math.abs(last[i].gridY - t.gridY - dy) > 1e-7))
    return;
  const rows = (x, y) => first.map((t) => ({ ...t, gridX: t.gridX + x, gridY: t.gridY + y }));
  const inside = (x, y) => first.every((t) => t.gridX + x >= 0 && t.gridY + y >= 0 && t.gridX + x + t.cells <= width / cell && t.gridY + y + (t.heightCells ?? t.cells) <= height / cell);
  if (!inside(0, 0) || !inside(dx, dy))
    return;
  const clear = (x, y, nx, ny) => first.every((t) => !movementBlocked({ ...t, gridX: t.gridX + x, gridY: t.gridY + y }, { gridX: t.gridX + nx, gridY: t.gridY + ny }, walls, cell));
  const chosenBlocked = route.slice(1).some((step, i) => step.some((token, j) => movementBlocked(route[i][j], token, walls, cell)));
  const shorter = (candidate) => candidate.length <= 512 && (chosenBlocked || routeMeasurements(candidate, 1, type).total + 1e-6 < routeMeasurements(route, 1, type).total) ? candidate : void 0;
  if (clear(0, 0, dx, dy))
    return shorter([first, last]);
  const heap = [];
  const push = (node) => {
    let i = heap.length;
    heap.push(node);
    while (i) {
      const p = i - 1 >> 1;
      if (heap[p].f <= node.f)
        break;
      heap[i] = heap[p];
      i = p;
    }
    heap[i] = node;
  };
  const pop = () => {
    const result = heap[0], tail = heap.pop();
    if (heap.length) {
      let i = 0;
      while (i * 2 + 1 < heap.length) {
        let child = i * 2 + 1;
        if (child + 1 < heap.length && heap[child + 1].f < heap[child].f)
          child++;
        if (heap[child].f >= tail.f)
          break;
        heap[i] = heap[child];
        i = child;
      }
      heap[i] = tail;
    }
    return result;
  };
  const hex = isHex(type), { steps, reach, cost } = movement(type);
  const key = hex ? (x, y) => `${Math.round(x * 1e4)},${Math.round(y * 1e4)}` : (x, y) => `${x},${y}`;
  const goal = key(dx, dy), arrived = hex ? (node) => key(node.x, node.y) === goal : (node) => node.x === dx && node.y === dy;
  const ahead = (x, y) => cost(dx - x, dy - y) * (hex ? 1.0001 : 1);
  const best = /* @__PURE__ */ new Map([[key(0, 0), 0]]);
  const deadline = performance.now() + (limits.milliseconds ?? 100);
  const budget = limits.nodes ?? 12e3;
  push({ x: 0, y: 0, g: 0, f: ahead(0, 0) });
  let explored = 0;
  while (heap.length && explored++ < budget) {
    if (performance.now() > deadline)
      return;
    const current = pop();
    if (current.g !== best.get(key(current.x, current.y)))
      continue;
    if (arrived(current)) {
      const points = [];
      for (let n = current; n; n = n.parent)
        points.push(n);
      points.reverse();
      const compact = [points[0]];
      for (let i = 1; i < points.length - 1; i++) {
        const a = compact.at(-1), b = points[i], c = points[i + 1];
        if (Math.abs((b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x)) > 1e-8)
          compact.push(b);
      }
      compact.push(current);
      return shorter(compact.map((n) => rows(n.x, n.y)));
    }
    const neighbors = steps.map(([x, y]) => [current.x + x, current.y + y]).filter(([x, y]) => !hex || key(x, y) !== goal);
    if (Math.hypot(current.x - dx, current.y - dy) <= reach)
      neighbors.push([dx, dy]);
    for (const [x, y] of neighbors) {
      const g = current.g + cost(x - current.x, y - current.y), id = key(x, y);
      if (g >= (best.get(id) ?? Infinity) || !inside(x, y) || !clear(current.x, current.y, x, y))
        continue;
      best.set(id, g);
      push({ x, y, g, f: g + ahead(x, y), parent: current });
    }
  }
}

// features/tokens/model/token-motion.js
var TOKEN_SETTLE_MS = 120;
function tokenTeleported(from, to) {
  return (from.teleportVersion ?? 0) !== (to.teleportVersion ?? 0);
}
function interpolateTokens(from, to, progress) {
  const starts = new Map(from.map((token) => [token.id, token]));
  const t = 1 - Math.pow(1 - Math.max(0, Math.min(1, progress)), 3);
  return to.map((token) => {
    const start = starts.get(token.id);
    if (!start || t === 1 || tokenTeleported(start, token))
      return token;
    return { ...token, gridX: start.gridX + (token.gridX - start.gridX) * t, gridY: start.gridY + (token.gridY - start.gridY) * t };
  });
}

// features/tokens/model/token-arrows.js
var arrows = /* @__PURE__ */ new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]);
var TokenArrows = class {
  held = /* @__PURE__ */ new Set();
  frame = 0;
  pending;
  waiting = false;
  repeat = false;
  constructor(move, request = (callback) => requestAnimationFrame(callback), cancel = (id) => cancelAnimationFrame(id)) {
    this.move = move;
    this.request = request;
    this.cancel = cancel;
  }
  direction() {
    return {
      x: Number(this.held.has("ArrowRight")) - Number(this.held.has("ArrowLeft")),
      y: Number(this.held.has("ArrowDown")) - Number(this.held.has("ArrowUp"))
    };
  }
  press(key) {
    if (!arrows.has(key)) return false;
    this.held.add(key);
    this.schedule();
    return true;
  }
  schedule(repeat = false) {
    this.pending = this.direction();
    this.repeat = repeat;
    if (this.frame) return;
    this.frame = this.request(() => {
      this.frame = 0;
      const direction = this.pending;
      this.pending = void 0;
      this.repeat = false;
      this.waiting = !!(direction.x || direction.y) && this.move(direction) === false && this.held.size > 0;
    });
  }
  release(key) {
    this.held.delete(key);
    if (this.repeat) this.pending = this.direction();
    if (!this.held.size) this.waiting = false;
  }
  resume() {
    if (!this.waiting) return;
    this.waiting = false;
    this.schedule(true);
  }
  clear() {
    this.cancel(this.frame);
    this.frame = 0;
    this.pending = void 0;
    this.waiting = false;
    this.repeat = false;
    this.held.clear();
  }
};

// features/tokens/model/token-teleports.js
function createTokenTeleports() {
  const markers = /* @__PURE__ */ new Map(), versions = /* @__PURE__ */ new Map();
  return {
    apply(rows, teleports = []) {
      const current = new Map(rows.map((token) => [token.id, token]));
      for (const id of versions.keys()) {
        if (!current.has(id)) {
          versions.delete(id);
          markers.delete(id);
        }
      }
      for (const token of rows)
        versions.set(token.id, Math.max(versions.get(token.id) ?? 0, token.version));
      for (const marker of Array.isArray(teleports) ? teleports : []) {
        const token = marker && current.get(marker.id);
        if (token && Number.isSafeInteger(marker.version) && marker.version > 0 && marker.version === token.version && marker.version === versions.get(marker.id))
          markers.set(marker.id, Math.max(markers.get(marker.id) ?? 0, marker.version));
      }
      return rows.map((token) => ({ ...token, teleportVersion: markers.get(token.id) ?? 0 }));
    },
    clear() {
      markers.clear();
      versions.clear();
    }
  };
}

// features/tokens/model/token-camera.js
var TokenCamera = class {
  #id;
  #point;
  update(view, grid, gm = false) {
    const candidates = view.interactive && !view.marquee && (!view.route.length || view.walking) ? view.displayed.filter((token2) => view.selected.includes(token2.id) && token2.canControl && (gm || !token2.hidden)) : [];
    const token = candidates.find((token2) => token2.id === this.#id) || candidates[0];
    if (!token) {
      this.#id = this.#point = void 0;
      return;
    }
    const point = {
      x: grid.x + (token.gridX + token.cells / 2) * grid.cell,
      y: grid.y + (token.gridY + (token.heightCells ?? token.cells) / 2) * grid.cell,
      halfWidth: token.cells * grid.cell / 2,
      halfHeight: (token.heightCells ?? token.cells) * grid.cell / 2
    };
    if (token.id !== this.#id) {
      this.#id = token.id;
      this.#point = point;
      return;
    }
    if (view.dragging) return;
    const moved = Math.hypot(point.x - this.#point.x, point.y - this.#point.y) > 1e-3;
    this.#point = point;
    if (moved) return point;
  }
};

// features/tokens/model/token-snapshots.js
function createTokenSnapshots() {
  let current = [];
  const pending = /* @__PURE__ */ new Set();
  function accept(rows) {
    const ids = new Set(rows.map((token) => token.id));
    for (const request of pending)
      for (const token of current)
        if (!ids.has(token.id)) request.removed.add(token.id);
    current = rows;
    return rows;
  }
  return {
    accept,
    begin() {
      const request = { original: new Map(current.map((token) => [token.id, token.version])), removed: /* @__PURE__ */ new Set() };
      pending.add(request);
      return request;
    },
    confirm(request, rows) {
      pending.delete(request);
      const latest = new Map(current.map((token) => [token.id, token]));
      const ids = new Set(rows.map((token) => token.id));
      const merged = rows.flatMap((token) => {
        const fresh = latest.get(token.id);
        if (!fresh && request.removed.has(token.id)) return [];
        return [fresh && fresh.version > token.version ? fresh : token];
      });
      for (const token of current) {
        const original = request.original.get(token.id);
        if (!ids.has(token.id) && (original === void 0 || token.version > original))
          merged.push(token);
      }
      return accept(merged);
    },
    cancel(request) {
      pending.delete(request);
    },
    clear() {
      current = [];
      pending.clear();
    }
  };
}

// features/tokens/ui/controller.js
import { renderingPreferences } from "/static/gravewright_maps/render-profile.js";

// widgets/game-board/model/board-input.js
var LONG_PRESS_MS = 700;

// features/tokens/ui/controller.js
function tokenController(element, options) {
  const props = { ...options.props }, emit = options.emit, nextTick = () => Promise.resolve();
  const box = (initial) => {
    let value = initial;
    return {
      get value() {
        return value;
      },
      set value(next) {
        value = next;
        options.repaint();
      }
    };
  };
  const derive = (read) => ({
    get value() {
      return read();
    }
  });
  const root = box(), selected = box([]), busy = box(false), error = box(""), context = box(), marquee = box(), sheet = box(), editor = box(), confirm = box(false), clipboard = box([]);
  const displayed = box(props.tokens), destinations = box([]);
  let animation = 0;
  const arrows2 = new TokenArrows(moveArrows);
  function stopAnimation() {
    cancelAnimationFrame(animation);
    animation = 0;
  }
  function present(rows) {
    displayed.value = rows;
    emit("preview", rows);
  }
  function merged(rows) {
    const changed = new Map(rows.map((t) => [t.id, t]));
    return remoteRows().map((t) => changed.get(t.id) ?? t);
  }
  function animate(rows, immediate = false) {
    stopAnimation();
    const previous = new Map(displayed.value.map((t) => [t.id, t]));
    const from = rows.map((t) => {
      const old = previous.get(t.id);
      return old && !old.crossLevel && !t.crossLevel && !tokenTeleported(old, t) && old.hidden === t.hidden && !movementBlocked(old, t, props.walls, props.cell) ? old : t;
    });
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches || renderingPreferences.current().capabilities.motion === "none";
    if (immediate || reduced || !rows.some((t, i) => t.gridX !== from[i].gridX || t.gridY !== from[i].gridY)) {
      present(rows);
      return;
    }
    const start = performance.now();
    const tick = (now) => {
      if (closed)
        return;
      const progress = Math.min(1, (now - start) / TOKEN_SETTLE_MS);
      present(interpolateTokens(from, rows, progress));
      if (progress < 1)
        animation = requestAnimationFrame(tick);
      else
        animation = 0;
    };
    present(interpolateTokens(from, rows, 0));
    animation = requestAnimationFrame(tick);
  }
  const remote = /* @__PURE__ */ new Map();
  let stream = "", livePositions = [], lastSent = 0;
  const livePaths = /* @__PURE__ */ new Map();
  let heartbeat;
  function remoteRows(rows = props.tokens) {
    return rows.map((t) => {
      const preview = remote.get(t.id);
      return preview && preview.version === t.version ? { ...t, gridX: preview.gridX, gridY: preview.gridY } : t;
    });
  }
  function transmit() {
    if (!stream || !livePositions.length || closed)
      return;
    lastSent = performance.now();
    emit("motion", {
      stream,
      phase: "update",
      positions: livePositions.map((p) => ({
        ...p,
        path: livePaths.get(p.id) ?? []
      }))
    });
    for (const p of livePositions)
      livePaths.set(p.id, [[p.gridX, p.gridY]]);
  }
  function publish(rows) {
    if (!stream)
      return;
    livePositions = rows.map(({ id, gridX, gridY, version }) => ({
      id,
      gridX: Number(gridX.toFixed(4)),
      gridY: Number(gridY.toFixed(4)),
      version
    }));
    for (const p of livePositions) {
      const path = livePaths.get(p.id) ?? [];
      path.push([p.gridX, p.gridY]);
      livePaths.set(p.id, path.slice(-16));
    }
    if (performance.now() - lastSent >= 100)
      transmit();
  }
  function finishBroadcast(phase) {
    if (heartbeat)
      clearInterval(heartbeat);
    heartbeat = void 0;
    if (stream)
      emit("motion", { stream, phase });
    stream = "";
    livePositions = [];
    livePaths.clear();
  }
  function receiveMotion(value) {
    const packet = value;
    if (closed || !packet || packet.scene_id !== scope.map || typeof packet.stream !== "string" || typeof packet.connection !== "string")
      return;
    const key2 = packet.connection + ":" + packet.stream;
    if (packet.phase === "update" && Array.isArray(packet.positions)) {
      for (const p of packet.positions) {
        const token = props.tokens.find((t) => t.id === p.id);
        if (token && p.version === token.version && Number.isFinite(p.gridX) && Number.isFinite(p.gridY))
          remote.set(p.id, {
            ...p,
            stream: key2,
            expires: performance.now() + 1500
          });
      }
    } else if (packet.phase === "cancel") {
      for (const [id, p] of remote)
        if (p.stream === key2)
          remote.delete(id);
    } else if (packet.phase === "end") {
      for (const p of remote.values())
        if (p.stream === key2)
          p.expires = performance.now() + 700;
    } else
      return;
    if (drag)
      present(merged(drag.current));
    else if (!busy.value)
      animate(remoteRows());
  }
  const expireRemote = setInterval(() => {
    let changed = false;
    for (const [id, p] of remote)
      if (p.expires <= performance.now()) {
        remote.delete(id);
        changed = true;
      }
    if (changed && !drag && !busy.value)
      animate(remoteRows());
  }, 250);
  const route = box([]), walking = box(false);
  let routeFrame = 0;
  const routeMeasurement = derive(() => routeMeasurements(route.value, props.measureValue, props.gridType));
  function formatDistance(value) {
    return `${formatNumber(value)} ${props.measureUnit || text("units")}`;
  }
  const routeLine = derive(() => route.value.map((step) => {
    const t = step[0];
    return `${(t.gridX + t.cells / 2) * props.cell},${(t.gridY + (t.heightCells ?? t.cells) / 2) * props.cell}`;
  }).join(" "));
  let suggestionKey, suggestionValue, suggestionInputs = [];
  const suggested = derive(() => {
    if (walking.value) return void 0;
    const inputs = [route.value, props.walls, props.cell, props.width, props.height, props.gridType];
    if (inputs.every((value, i) => value === suggestionInputs[i])) return suggestionValue;
    suggestionInputs = inputs;
    const key2 = JSON.stringify(inputs);
    if (key2 !== suggestionKey) {
      suggestionKey = key2;
      suggestionValue = suggestTokenRoute(route.value, props.walls, props.cell, props.width, props.height, {}, props.gridType);
    }
    return suggestionValue;
  });
  const suggestedMeasurement = derive(() => suggested.value ? routeMeasurements(suggested.value, props.measureValue, props.gridType) : void 0);
  const suggestedLine = derive(() => suggested.value?.map((step) => {
    const t = step[0];
    return `${(t.gridX + t.cells / 2) * props.cell},${(t.gridY + (t.heightCells ?? t.cells) / 2) * props.cell}`;
  }).join(" "));
  const routeEnd = derive(() => route.value.at(-1)?.[0]);
  function useSuggestedRoute() {
    const candidate = suggested.value;
    if (walking.value || busy.value || !candidate)
      return;
    route.value = candidate;
    error.value = "";
  }
  function startBroadcast() {
    finishBroadcast("cancel");
    stream = crypto.randomUUID();
    lastSent = 0;
    heartbeat = setInterval(() => {
      if (performance.now() - lastSent >= 100)
        transmit();
    }, 250);
  }
  function addWaypoint(p, free) {
    if (busy.value || drag)
      return;
    const first = route.value[0] ?? selection.value.filter((t) => t.canControl && !t.locked).map((t) => ({ ...t }));
    if (!first.length) {
      error.value = text("Select a token you control.");
      return;
    }
    const previous = route.value.at(-1) ?? first;
    if (route.value.length >= MAX_ROUTE_POINTS + 1) {
      error.value = text("The route accepts up to {0} points.", MAX_ROUTE_POINTS);
      return;
    }
    const anchor = previous[0];
    const delta = {
      x: p.x - (anchor.gridX + anchor.cells / 2) * props.cell,
      y: p.y - (anchor.gridY + (anchor.heightCells ?? anchor.cells) / 2) * props.cell
    };
    const next = previous.map((t) => ({
      ...t,
      ...position(t, delta, props.cell, props.width, props.height, props.grid && !free, props.gridType)
    }));
    if (next.every((t, i) => t.gridX === previous[i].gridX && t.gridY === previous[i].gridY))
      return;
    stopAnimation();
    context.value = void 0;
    error.value = "";
    route.value = [...route.value.length ? route.value : [first], next];
  }
  function walkRoute() {
    if (walking.value || busy.value || route.value.length < 2)
      return;
    const steps = route.value, first = steps[0], lengths = routeLengths(steps);
    if (first.some((t) => !props.tokens.some((v) => v.id === t.id && v.version === t.version && v.canControl && !v.locked))) {
      cancel();
      error.value = "A rota foi cancelada porque um token mudou.";
      return;
    }
    if ((!props.gm || props.restrictGmMovement) && steps.slice(1).some((step, i) => step.some((t, j) => movementBlocked(steps[i][j], t, props.walls, props.cell)))) {
      cancel();
      error.value = "A rota foi bloqueada por uma parede.";
      return;
    }
    stopAnimation();
    walking.value = true;
    busy.value = true;
    startBroadcast();
    let previousFrame, distance = 0, passed = 0;
    const tick = (now) => {
      if (closed || !walking.value)
        return;
      if (previousFrame !== void 0)
        distance += Math.min(100, Math.max(0, now - previousFrame)) / 1e3 * ROUTE_CELLS_PER_SECOND;
      previousFrame = now;
      const sample = routePosition(steps, lengths, distance);
      while (passed < sample.passed) {
        passed++;
        publish(steps[passed]);
      }
      present(merged(sample.tokens));
      publish(sample.tokens);
      if (!sample.done) {
        routeFrame = requestAnimationFrame(tick);
        return;
      }
      routeFrame = 0;
      walking.value = false;
      route.value = [];
      const paths = new Map(first.map((t, i) => [
        t.id,
        steps.map((step) => ({
          gridX: step[i].gridX,
          gridY: step[i].gridY
        }))
      ]));
      transmit();
      saveMoves(first, steps.at(-1), paths, true);
    };
    publish(first);
    routeFrame = requestAnimationFrame(tick);
  }
  const onLayer = (t) => !t.crossLevel && (t.layer || (t.hidden ? "gm" : "game")) === (props.layer || "game");
  const selectable = (tokens) => tokens.filter(onLayer);
  const selection = derive(() => props.tokens.filter((t) => onLayer(t) && selected.value.includes(t.id)));
  const interactive = derive(() => props.tool === "select");
  let closed = false, queue = Promise.resolve(), drag;
  function accepted(result) {
    if (!closed) emit("changed", result.tokens);
    return result;
  }
  const abort = new AbortController(), reader = { list: () => options.read() }, writer = {
    command: (_a, _b, action, data) => options.command(action, data).then(accepted),
    move: (_a, id, data) => options.command("move", { id, ...data }).then(accepted)
  }, scope = {
    container: props.containerId,
    block: props.blockId,
    map: props.mapId
  };
  const undo = box([]), redo = box([]);
  let pressTimer;
  function clearPress() {
    if (pressTimer)
      clearTimeout(pressTimer);
    pressTimer = void 0;
  }
  let lastPoint = { x: 0, y: 0 };
  function point(e) {
    const r = root.value.getBoundingClientRect();
    return {
      x: (e.clientX - r.left - props.viewport.x) / props.viewport.scale,
      y: (e.clientY - r.top - props.viewport.y) / props.viewport.scale
    };
  }
  function stop(e) {
    e.preventDefault();
    e.stopPropagation();
  }
  async function run(operation) {
    queue = queue.then(async () => {
      if (closed)
        return;
      busy.value = true;
      error.value = "";
      let recover = false;
      try {
        const result = await operation();
        recover = result?.recover === true;
        if (!closed && !recover) animate(remoteRows());
      } catch (e) {
        recover = true;
        if (!closed)
          error.value = text("Could not complete the action. Check permissions or reload the scene state.");
      } finally {
        if (!closed) {
          if (recover) {
            try {
              const rows = await reader.list(scope.container, scope.map);
              if (!closed) {
                emit("changed", rows);
                animate(remoteRows(rows));
                emit("refresh");
              }
            } catch {
              if (!closed)
                animate(remoteRows());
            }
          }
          if (!closed) {
            finishBroadcast(error.value ? "cancel" : "end");
            await nextTick();
            busy.value = false;
            if (recover) arrows2.clear();
            else arrows2.resume();
          }
        }
      }
    });
    return queue;
  }
  function command(action, data = {}, ids = selected.value) {
    const chosen = [...ids];
    context.value = void 0;
    void run(async () => {
      const result = await writer.command(scope.container, scope.map, action, {
        tokenIds: chosen,
        ...data
      });
      if (closed)
        return;
      editor.value = void 0;
      confirm.value = false;
      if (result.createdIds.length)
        selected.value = result.createdIds;
      return result;
    });
  }
  function down(e) {
    if (!interactive.value)
      return;
    arrows2.clear();
    const p = point(e), token = hitToken(p, selectable(displayed.value), props.cell);
    if (e.button === 0 && e.ctrlKey && selected.value.length) {
      stop(e);
      addWaypoint(p, e.altKey);
      return;
    }
    if (route.value.length) {
      if (e.button === 0)
        stop(e);
      return;
    }
    if (e.button === 2) {
      if (token && (props.gm || token.canControl))
        stop(e);
      return;
    }
    if (e.button !== 0)
      return;
    if (token) {
      stop(e);
      if (busy.value)
        return;
      if (e.shiftKey) {
        selected.value = selected.value.includes(token.id) ? selected.value.filter((id) => id !== token.id) : [...selected.value, token.id];
        return;
      }
      if (!selected.value.includes(token.id))
        selected.value = [token.id];
      if (!token.canControl || token.locked)
        return;
    } else {
      stop(e);
      if (busy.value)
        return;
      marquee.value = { from: p, to: p };
    }
    stopAnimation();
    const original = token ? selection.value.filter((t) => t.canControl && !t.locked).map((t) => ({ ...t })) : [];
    const visualOrigin = original.map((t) => {
      const visual = displayed.value.find((v) => v.id === t.id);
      return {
        ...t,
        gridX: visual?.gridX ?? t.gridX,
        gridY: visual?.gridY ?? t.gridY
      };
    });
    drag = {
      pointer: e.pointerId,
      from: p,
      original,
      visualOrigin,
      current: visualOrigin,
      paths: new Map(original.map((t, i) => [
        t.id,
        [
          { gridX: t.gridX, gridY: t.gridY },
          { gridX: visualOrigin[i].gridX, gridY: visualOrigin[i].gridY }
        ]
      ])),
      moved: false,
      additive: e.shiftKey,
      selection: [...selected.value]
    };
    if (original.length)
      startBroadcast();
    context.value = void 0;
    root.value?.setPointerCapture(e.pointerId);
    clearPress();
    pingShift = e.shiftKey;
    if (!token)
      pressTimer = setTimeout(() => {
        if (!closed && drag)
          emit("ping", p, pingShift);
      }, LONG_PRESS_MS);
  }
  function move(e) {
    lastPoint = point(e);
    pingShift = e.shiftKey;
    if (drag && Math.hypot(lastPoint.x - drag.from.x, lastPoint.y - drag.from.y) * props.viewport.scale > 10)
      clearPress();
    if (!interactive.value)
      return;
    if (!drag) {
      emit("hover", hitToken(lastPoint, selectable(props.tokens), props.cell)?.id);
      return;
    }
    if (drag.pointer !== e.pointerId)
      return;
    stop(e);
    if (!drag.original.length) {
      drag.moved = Math.hypot(lastPoint.x - drag.from.x, lastPoint.y - drag.from.y) * props.viewport.scale >= 3;
      marquee.value = { from: drag.from, to: lastPoint };
      selected.value = [
        .../* @__PURE__ */ new Set([
          ...drag.additive ? drag.selection : [],
          ...props.tokens.filter((t) => onLayer(t) && inMarquee(t, drag.from, lastPoint, props.cell) && (props.gm || t.canControl)).map((t) => t.id)
        ])
      ];
      return;
    }
    if (!drag.moved && Math.hypot(lastPoint.x - drag.from.x, lastPoint.y - drag.from.y) * props.viewport.scale < 3)
      return;
    const delta = {
      x: lastPoint.x - drag.from.x,
      y: lastPoint.y - drag.from.y
    }, next = drag.visualOrigin.map((t) => ({
      ...t,
      ...position(t, delta, props.cell, props.width, props.height, false)
    }));
    if ((!props.gm || props.restrictGmMovement) && next.some((t, i) => movementBlocked(drag.current[i], t, props.walls, props.cell))) {
      error.value = text("Movement blocked by a wall.");
      return;
    }
    if (next.some((t) => (drag.paths.get(t.id)?.length ?? 0) >= 511)) {
      error.value = text("Release the token to finish this movement segment.");
      return;
    }
    error.value = "";
    drag.moved = true;
    drag.current = next;
    for (const t of next) {
      const path = drag.paths.get(t.id);
      const last = path[path.length - 1];
      if (last.gridX !== t.gridX || last.gridY !== t.gridY)
        path.push({ gridX: t.gridX, gridY: t.gridY });
    }
    destinations.value = props.grid && !e.altKey ? next.map((t) => ({
      ...t,
      ...position(t, { x: 0, y: 0 }, props.cell, props.width, props.height, true, props.gridType)
    })).filter((t, i) => props.gm && !props.restrictGmMovement || !movementBlocked(next[i], t, props.walls, props.cell)) : [];
    present(merged(next));
    publish(next);
  }
  function up(e) {
    clearPress();
    if (!drag || drag.pointer !== e.pointerId)
      return;
    stop(e);
    const d = drag;
    drag = void 0;
    destinations.value = [];
    marquee.value = void 0;
    if (root.value?.hasPointerCapture(e.pointerId))
      root.value.releasePointerCapture(e.pointerId);
    if (d.original.length && d.moved) {
      const target = d.current.map((t) => {
        const snapped = {
          ...t,
          ...position(t, { x: 0, y: 0 }, props.cell, props.width, props.height, props.grid && !e.altKey, props.gridType)
        };
        return (!props.gm || props.restrictGmMovement) && movementBlocked(t, snapped, props.walls, props.cell) ? t : snapped;
      });
      for (const t of target) {
        const path = d.paths.get(t.id);
        const last = path.at(-1);
        if (last.gridX !== t.gridX || last.gridY !== t.gridY)
          path.push({ gridX: t.gridX, gridY: t.gridY });
      }
      publish(target);
      transmit();
      saveMoves(d.original, target, d.paths, true);
    } else {
      finishBroadcast("cancel");
      if (!d.original.length && !d.additive && !d.moved)
        selected.value = [];
    }
  }
  function cancel() {
    arrows2.clear();
    clearPress();
    stopAnimation();
    finishBroadcast("cancel");
    cancelAnimationFrame(routeFrame);
    routeFrame = 0;
    route.value = [];
    if (walking.value) {
      walking.value = false;
      busy.value = false;
    }
    if (drag && root.value?.hasPointerCapture(drag.pointer))
      root.value.releasePointerCapture(drag.pointer);
    drag = void 0;
    marquee.value = void 0;
    destinations.value = [];
    displayed.value = remoteRows();
    if (!closed)
      present(displayed.value);
    else
      emit("preview", void 0);
  }
  function saveMoves(from, to, paths, record, after) {
    to = to.filter((t) => {
      const old = from.find((value) => value.id === t.id);
      return old && (old.gridX !== t.gridX || old.gridY !== t.gridY || (paths.get(t.id) ?? []).some((point2) => point2.gridX !== old.gridX || point2.gridY !== old.gridY));
    });
    if (!to.length) {
      finishBroadcast("cancel");
      after?.();
      return;
    }
    animate(merged(to));
    void run(async () => {
      const accepted2 = [], starts = [];
      let failed = 0;
      for (const t of to) {
        const old = from.find((v) => v.id === t.id);
        try {
          const result = await writer.move(scope.container, t.id, {
            gridX: t.gridX,
            gridY: t.gridY,
            expectedVersion: old.version,
            path: paths.get(t.id)
          });
          const moved = result.tokens.find((token) => token.id === t.id);
          if (moved) {
            accepted2.push(moved);
            starts.push(old);
          }
        } catch {
          failed++;
        }
      }
      if (closed)
        return;
      if (failed)
        error.value = text("{0} movement(s) refused: wall, locked token, no control, or a change in another window.", failed);
      if (!failed)
        after?.();
      if (record && accepted2.length) {
        undo.value = [
          ...undo.value.slice(-49),
          { from: starts, to: accepted2, paths }
        ];
        redo.value = [];
      }
      return { recover: failed > 0 };
    });
  }
  function history(back) {
    if (busy.value)
      return;
    const source = back ? undo : redo, destination = back ? redo : undo;
    const item = source.value.at(-1);
    if (!item)
      return;
    const target = back ? item.from : item.to, from = target.map((t) => props.tokens.find((v) => v.id === t.id)).filter((t) => !!t);
    const path = new Map([...item.paths].map(([id, points]) => [
      id,
      back ? [...points].reverse() : points
    ]));
    if (from.length !== target.length) {
      error.value = text("A token in this movement is no longer in the scene.");
      return;
    }
    saveMoves(from, target, path, false, () => {
      source.value.pop();
      destination.value.push(item);
    });
  }
  function menu(e) {
    if (!interactive.value)
      return;
    const token = hitToken(point(e), selectable(displayed.value), props.cell);
    if (!token || !props.gm && !token.canControl)
      return;
    stop(e);
    if (!selected.value.includes(token.id))
      selected.value = [token.id];
    context.value = { x: e.clientX, y: e.clientY, token };
  }
  function double(e) {
    if (!interactive.value)
      return;
    const token = hitToken(point(e), selectable(displayed.value), props.cell);
    if (token?.canOpenSheet) {
      stop(e);
      cancel();
      sheet.value = { ...token };
    }
  }
  function edit(mode) {
    context.value = void 0;
    editor.value = { mode, tokens: selection.value.map((t) => ({ ...t })) };
  }
  function copy() {
    clipboard.value = selection.value.map((t) => t.id);
    context.value = void 0;
  }
  function paste() {
    if (props.gm && clipboard.value.length)
      command("duplicate", {}, clipboard.value);
  }
  let pingShift = false;
  function keys(e) {
    pingShift = e.shiftKey;
    if (props.externalMixed || !interactive.value || e.defaultPrevented || e.target instanceof Element && e.target.closest("input,textarea,select,[contenteditable=true],[role=dialog],.directory-context-menu"))
      return;
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === "Escape") {
      cancel();
      context.value = void 0;
      selected.value = [];
      return;
    }
    if (!route.value.length && !drag && selection.value.length && arrows2.press(e.key)) {
      stop(e);
      return;
    }
    if (busy.value || route.value.length) return;
    if (mod && e.key.toLowerCase() === "a") {
      stop(e);
      arrows2.clear();
      selected.value = props.tokens.filter((t) => onLayer(t) && (props.gm || t.canControl)).map((t) => t.id);
      return;
    }
    if (mod && e.key.toLowerCase() === "c") {
      stop(e);
      copy();
      return;
    }
    if (mod && e.key.toLowerCase() === "v") {
      stop(e);
      paste();
      return;
    }
    if (mod && ["z", "y"].includes(e.key.toLowerCase())) {
      stop(e);
      history(e.key.toLowerCase() === "z" && !e.shiftKey);
      return;
    }
    if (["Delete", "Backspace"].includes(e.key) && props.gm && selection.value.length) {
      stop(e);
      confirm.value = true;
      return;
    }
  }
  function moveArrows(step) {
    if (closed || props.externalMixed || !interactive.value || route.value.length || !selection.value.length || drag) return;
    if (busy.value) return false;
    const from = selection.value.filter((t) => t.canControl && !t.locked);
    const to = arrowStep(from, step, props.cell, props.width, props.height, props.gridType);
    if (!to) return;
    if ((!props.gm || props.restrictGmMovement) && to.some((t, i) => movementBlocked(from[i], t, props.walls, props.cell))) {
      error.value = text("Movement blocked by a wall.");
      return;
    }
    saveMoves(from, to, new Map(to.map((t, i) => [
      t.id,
      [
        { gridX: from[i].gridX, gridY: from[i].gridY },
        { gridX: t.gridX, gridY: t.gridY }
      ]
    ])), true);
  }
  function keyup(e) {
    pingShift = e.shiftKey;
    if (e.key === "Control" && !e.ctrlKey && route.value.length) {
      walkRoute();
      return;
    }
    arrows2.release(e.key);
  }
  function blur() {
    cancel();
  }
  root.value = element;
  const events = {
    pointerdown: down,
    pointermove: move,
    pointerup: up,
    pointercancel: cancel,
    contextmenu: menu,
    dblclick: double
  };
  const listeners2 = Object.entries(events).map(([name, fn]) => {
    const handler = (e) => {
      fn(e);
      if (name !== "pointermove") options.repaint();
    };
    element.addEventListener(name, handler);
    return [name, handler];
  });
  const key = (e) => {
    keys(e);
    options.repaint();
  };
  window.addEventListener("keydown", key);
  window.addEventListener("keyup", keyup);
  window.addEventListener("blur", blur);
  const focus = () => arrows2.clear();
  window.addEventListener("focusin", focus);
  return {
    get view() {
      return {
        displayed: displayed.value,
        destinations: destinations.value,
        selected: selected.value,
        selection: selection.value,
        context: context.value,
        editor: editor.value,
        sheet: sheet.value,
        confirm: confirm.value,
        clipboard: clipboard.value,
        busy: busy.value,
        error: error.value,
        marquee: marquee.value,
        route: route.value,
        routeLine: routeLine.value,
        routeMeasurement: routeMeasurement.value,
        suggestedLine: suggestedLine.value,
        suggestedMeasurement: suggestedMeasurement.value,
        routeEnd: routeEnd.value,
        walking: walking.value,
        dragging: !!drag?.original.length,
        routeBlocked: route.value.slice(1).some((step, i) => step.some((token, j) => movementBlocked(route.value[i][j], token, props.walls, props.cell))),
        undo: undo.value,
        redo: redo.value,
        interactive: interactive.value
      };
    },
    receiveMotion,
    call(name, ...args) {
      const methods = {
        command,
        edit,
        copy,
        paste,
        select: (ids) => {
          arrows2.clear();
          selected.value = ids;
        },
        history,
        cancel,
        useSuggestedRoute,
        closeContext: () => context.value = void 0,
        closeEditor: () => editor.value = void 0,
        closeSheet: () => sheet.value = void 0,
        closeConfirm: () => confirm.value = false,
        remove: () => {
          context.value = void 0;
          confirm.value = true;
        },
        openSheet: (t) => {
          sheet.value = t;
          context.value = void 0;
        }
      };
      const result = methods[name](...args);
      options.repaint();
      return result;
    },
    update(next, repaint = true) {
      const oldTool = props.tool, oldLayer = props.layer;
      const wasRestricted = !props.gm || props.restrictGmMovement;
      Object.assign(props, next);
      if (props.externalMixed) arrows2.clear();
      if (!wasRestricted && (!props.gm || props.restrictGmMovement)) cancel();
      if (oldLayer !== props.layer) {
        selected.value = [];
        context.value = void 0;
      }
      if (oldTool !== props.tool || oldLayer !== props.layer)
        cancel();
      if (next.tokens) {
        const rows = props.tokens;
        if (sheet.value) {
          const fresh = rows.find((t) => t.id === sheet.value.id);
          if (!fresh?.canOpenSheet || fresh.linkMode !== sheet.value.linkMode || sheet.value.canControl && !fresh.canControl)
            sheet.value = void 0;
        }
        const remaining = selected.value.filter((id) => rows.some((t) => t.id === id && onLayer(t)));
        if (remaining.length !== selected.value.length) arrows2.clear();
        selected.value = remaining;
        if (drag?.original.some((t) => !rows.some((r) => r.id === t.id && r.version === t.version && r.canControl && !r.locked)))
          cancel();
        if (route.value.length && route.value[0].some((t) => !rows.some((r) => r.id === t.id && r.version === t.version && r.canControl && !r.locked)))
          cancel();
        for (const [id, p] of remote)
          if (!rows.some((t) => t.id === id && t.version === p.version))
            remote.delete(id);
        if (!drag && !busy.value)
          animate(remoteRows());
      }
      if (next.walls && walking.value && route.value.length && (!props.gm || props.restrictGmMovement) && route.value.slice(1).some((step, i) => step.some((t, j) => movementBlocked(route.value[i][j], t, props.walls, props.cell))))
        cancel();
      if (repaint) options.repaint();
    },
    destroy() {
      closed = true;
      abort.abort();
      clearInterval(expireRemote);
      remote.clear();
      cancel();
      for (const [name, fn] of listeners2)
        element.removeEventListener(name, fn);
      window.removeEventListener("keydown", key);
      window.removeEventListener("keyup", keyup);
      window.removeEventListener("blur", blur);
      window.removeEventListener("focusin", focus);
    }
  };
}
export {
  TokenCamera,
  createTokenSnapshots,
  createTokenTeleports,
  tokenController
};
