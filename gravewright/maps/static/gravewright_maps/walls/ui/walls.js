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

// features/walls/ui/walls.js
var box = (value) => ({ value });
var derive = (read) => ({ get value() {
  return read();
} });
function wallController(element, options) {
  const props = { ...options.props };
  const emit = options.emit;
  const reader = { state: () => options.read() };
  const writer = { command: (_a, _b, area, action2, data) => options.command(area, action2, data) };
  const root = box(), selected = box([]), clipboard = box([]), choice = box("normal"), picker = box(false), editing = box(), busy = box(false), error = box(""), clearConfirm = box(false);
  const context = box(), start = box(), cursor = box({ x: 0, y: 0 }), marquee = box();
  const preset = derive(() => wallPresets.find((p) => p.id === choice.value));
  let drag, pendingNode, closed = false, cancelledByRightClick = false;
  let queue = Promise.resolve();
  const scope = { container: props.containerId, block: props.blockId };
  const abort = new AbortController();
  const rendered = derive(() => props.state.walls.map((w) => {
    const edit2 = pendingNode || (drag?.type === "node" ? drag : void 0);
    if (edit2?.node) {
      const n = edit2.node, to = edit2.destination || cursor.value;
      return { ...w, ...!edit2.detach || w.id === n.wall.id ? Object.fromEntries([1, 2].filter((i) => (!edit2.detach || i === n.endpoint) && Math.hypot(w[`x${i}`] - n.x, w[`y${i}`] - n.y) <= 1).flatMap((i) => [[`x${i}`, to.x], [`y${i}`, to.y]])) : {} };
    }
    return w;
  }));
  async function run(area, action2, data, after, { refreshOnError = false, onError, batches } = {}) {
    queue = queue.then(async () => {
      if (closed)
        return;
      busy.value = true;
      error.value = "";
      options.repaint();
      try {
        let result;
        for (const payload of batches || [data]) {
          if (closed) return;
          result = await writer.command(scope.container, scope.block, area, action2, payload);
        }
        if (closed)
          return;
        const state = await reader.state(scope.container, scope.block);
        if (!closed) {
          emit("changed", state);
          after?.(result);
        }
      } catch (cause) {
        if (!closed) {
          onError?.(cause);
          error.value = refreshOnError && cause?.message ? text(cause.message) : text("Could not save the wall. Check the data and try again.");
          if (refreshOnError) {
            try {
              const state = await reader.state(scope.container, scope.block);
              if (!closed) emit("changed", state);
            } catch {
            }
          }
        }
      } finally {
        if (!closed) {
          busy.value = false;
          pendingNode = void 0;
          options.repaint();
        }
      }
    });
    return queue;
  }
  function point(e) {
    const r = root.value.getBoundingClientRect();
    return { x: (e.clientX - r.left - props.viewport.x) / props.viewport.scale, y: (e.clientY - r.top - props.viewport.y) / props.viewport.scale };
  }
  function target(e) {
    const p = point(e);
    if (e.ctrlKey || e.metaKey)
      return p;
    return snap(p, props.state.walls, 10 / props.viewport.scale, e.shiftKey ? { type: props.gridType, cell: props.cell, ...props.origin } : void 0, drag?.type === "node" ? drag.node : void 0);
  }
  function action(id) {
    const was = picker.value;
    cancel();
    editing.value = void 0;
    context.value = void 0;
    picker.value = id === "wall" && !was;
    if (id === "clear-walls")
      clearConfirm.value = true;
  }
  function choose(id) {
    choice.value = id;
    picker.value = false;
    emit("tool", "wall");
  }
  function stop(e) {
    e.preventDefault();
    e.stopPropagation();
  }
  function down(e) {
    cancelledByRightClick = false;
    if (e.button === 2 && (start.value || drag)) {
      stop(e);
      cancel();
      context.value = void 0;
      cancelledByRightClick = true;
      return;
    }
    if (e.button === 2 && hitWall(point(e), props.state.walls, 10 / props.viewport.scale)) {
      stop(e);
      return;
    }
    if (e.button !== 0 || props.tool === "measure")
      return;
    stop(e);
    context.value = void 0;
    if (busy.value || picker.value || editing.value || clearConfirm.value)
      return;
    const p = point(e), node = hitNode(p, props.state.walls, 8 / props.viewport.scale), hit = hitWall(p, props.state.walls, 8 / props.viewport.scale);
    let type = "draw";
    if (!start.value && node) {
      type = "node";
      selected.value = [node.wall.id];
      cursor.value = { x: node.x, y: node.y };
    } else if (!start.value && hit) {
      type = "select";
      if (!selected.value.includes(hit.id))
        selected.value = e.shiftKey ? [...selected.value, hit.id] : [hit.id];
      else if (e.shiftKey) {
        selected.value = selected.value.filter((id) => id !== hit.id);
        return;
      }
    } else if (props.tool === "select") {
      type = "marquee";
      marquee.value = { from: p, to: p };
    } else if (start.value) {
      void create(target(e), !e.altKey);
      return;
    } else {
      start.value = target(e);
      cursor.value = start.value;
    }
    drag = { pointer: e.pointerId, type, from: p, to: p, node, detach: e.shiftKey, original: [...selected.value], additive: e.shiftKey };
    if (type === "marquee" && !e.shiftKey)
      selected.value = [];
    root.value?.setPointerCapture(e.pointerId);
  }
  function move(e) {
    cursor.value = target(e);
    if (!drag) {
      return;
    }
    if (drag.pointer !== e.pointerId)
      return;
    stop(e);
    drag.to = point(e);
    if (drag.type === "marquee") {
      marquee.value = { from: drag.from, to: drag.to };
      selected.value = [.../* @__PURE__ */ new Set([...drag.additive ? drag.original : [], ...props.state.walls.filter((w) => enclosed(w, drag.from, drag.to)).map((w) => w.id)])];
    }
  }
  function up(e) {
    if (!drag || drag.pointer !== e.pointerId)
      return;
    stop(e);
    const destination = target(e), d = drag;
    drag = void 0;
    root.value?.releasePointerCapture(e.pointerId);
    marquee.value = void 0;
    const released = point(e);
    const distance = Math.hypot(released.x - d.from.x, released.y - d.from.y) * props.viewport.scale;
    if (d.type === "draw" && distance >= 5)
      void create(target(e), !e.altKey);
    if (d.type === "node" && d.node) {
      if (distance < 3) {
        if (["wall", "door"].includes(props.tool))
          start.value = { x: d.node.x, y: d.node.y };
        return;
      }
      const p = destination;
      if (p.x === d.node.x && p.y === d.node.y) return;
      pendingNode = { ...d, destination: p };
      void run("walls", d.detach ? "move-endpoint" : "move-node", d.detach ? { wall_id: d.node.wall.id, endpoint: d.node.endpoint, to_x: p.x, to_y: p.y } : { from_x: d.node.x, from_y: d.node.y, to_x: p.x, to_y: p.y }, void 0, { refreshOnError: true });
    }
  }
  async function create(end, chain) {
    if (!start.value || Math.hypot(end.x - start.value.x, end.y - start.value.y) < 2)
      return;
    const from = start.value, kind = props.tool === "door" ? "door" : "wall";
    start.value = kind === "wall" && chain ? end : void 0;
    const p = preset.value;
    await run("walls", "create", { kind, x1: from.x, y1: from.y, x2: end.x, y2: end.y, ...kind === "wall" ? { presentation: p.presentation, behavior: p.behavior, vertical: p.vertical } : {} }, (r) => {
      selected.value = [r.wall.id];
      if (kind === "wall" && p.vertical) {
        editing.value = r.wall;
        start.value = void 0;
      }
    });
    if (error.value)
      start.value = void 0;
  }
  function cancel() {
    if (drag && root.value?.hasPointerCapture(drag.pointer))
      root.value.releasePointerCapture(drag.pointer);
    drag = void 0;
    start.value = void 0;
    marquee.value = void 0;
  }
  function menu(e) {
    if (cancelledByRightClick || start.value || drag) {
      stop(e);
      cancel();
      context.value = void 0;
      cancelledByRightClick = false;
      return;
    }
    const p = point(e), w = hitWall(p, props.state.walls, 10 / props.viewport.scale);
    if (!w)
      return;
    stop(e);
    start.value = void 0;
    if (!selected.value.includes(w.id))
      selected.value = [w.id];
    context.value = { x: e.clientX, y: e.clientY, world: p, wall: w };
  }
  function copy() {
    clipboard.value = props.state.walls.filter((w) => selected.value.includes(w.id)).map((w) => ({ ...w }));
    context.value = void 0;
  }
  function paste(p = cursor.value) {
    if (!clipboard.value.length)
      return;
    const minX = Math.min(...clipboard.value.flatMap((w) => [w.x1, w.x2])), minY = Math.min(...clipboard.value.flatMap((w) => [w.y1, w.y2]));
    void run("wall-selection", "paste", { walls: clipboard.value.map((w) => ({ ...wallPayload(w), door_state: w.door_state ?? "closed", discovered: Boolean(w.discovered), x1: w.x1 + p.x - minX, y1: w.y1 + p.y - minY, x2: w.x2 + p.x - minX, y2: w.y2 + p.y - minY })) }, (r) => selected.value = r.walls);
    context.value = void 0;
  }
  function remove() {
    if (!selected.value.length || busy.value)
      return;
    const ids = [...selected.value], batches = [];
    for (let offset = 0; offset < ids.length; offset += 500)
      batches.push({ wall_ids: ids.slice(offset, offset + 500) });
    cancel();
    context.value = void 0;
    options.confirm(ids.length, () => run(
      "wall-selection",
      "delete",
      batches[0],
      () => {
        selected.value = [];
        editing.value = void 0;
      },
      { batches, refreshOnError: true }
    ));
  }
  function split(w, p) {
    if (w.kind === "door")
      return;
    context.value = void 0;
    cancel();
    void run("walls", "split", { wall_id: w.id, x: p.x, y: p.y });
  }
  function setDoorState(w, doorState) {
    context.value = void 0;
    void run("walls", "update", { wall_id: w.id, version: w.version, door_state: doorState }, void 0, { refreshOnError: true });
  }
  function operate(w, lock = false) {
    if (lock) {
      setDoorState(w, w.door_state === "locked" ? "closed" : "locked");
      return;
    }
    if (props.gm && w.door_state === "locked") {
      emit("door-locked", w.id);
      return;
    }
    context.value = void 0;
    void run("walls", "door", { wall_id: w.id, door_state: w.door_state === "open" ? "closed" : "open" }, (result) => {
      emit("door-operated", w.id);
      if (w.door_state === "locked" && result?.wall?.door_state === "locked") emit("door-locked", w.id);
    }, {
      refreshOnError: true,
      onError: (cause) => {
        if (w.door_state === "locked" && cause?.message === "This door cannot be operated.") emit("door-locked", w.id);
        else emit("door-error", cause?.message || "Could not save the wall. Check the data and try again.");
      }
    });
  }
  function double(e) {
    const p = point(e), w = hitWall(p, props.state.walls, 8 / props.viewport.scale);
    if (!w)
      return;
    stop(e);
    cancel();
    if (w.kind === "door") {
      operate(w);
      return;
    }
    if (!hitNode(p, [w], 8 / props.viewport.scale))
      split(w, p);
  }
  function edit(w) {
    editing.value = { ...w };
    context.value = void 0;
    cancel();
  }
  function key(e) {
    if (props.tool === "managed")
      return;
    if (e.target instanceof Element && e.target.closest("input,textarea,select,[contenteditable=true],[role=dialog],.house-menu"))
      return;
    if (e.key === "Escape") {
      cancel();
      selected.value = [];
      context.value = void 0;
      picker.value = false;
      clearConfirm.value = false;
      return;
    }
    if (busy.value)
      return;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "a") {
      stop(e);
      selected.value = props.state.walls.map((w) => w.id);
    }
    if (mod && e.key.toLowerCase() === "c") {
      stop(e);
      copy();
    }
    if (mod && e.key.toLowerCase() === "v") {
      stop(e);
      paste();
    }
    if (["Delete", "Backspace"].includes(e.key) && selected.value.length) {
      stop(e);
      remove();
    }
  }
  root.value = element;
  const repaint = () => options.repaint();
  const events = { pointerdown: down, pointermove: move, pointerup: up, pointercancel: cancel, contextmenu: menu, dblclick: double };
  const listeners2 = Object.entries(events).map(([name, fn]) => {
    const handler = (e) => {
      fn(e);
      repaint();
    };
    element.addEventListener(name, handler);
    return [name, handler];
  });
  const keyboard = (e) => {
    key(e);
    repaint();
  };
  window.addEventListener("keydown", keyboard);
  return {
    get view() {
      return { selected: selected.value, clipboard: clipboard.value, choice: choice.value, picker: picker.value, editing: editing.value, busy: busy.value, error: error.value, clearConfirm: clearConfirm.value, context: context.value, start: start.value, cursor: cursor.value, preset: preset.value, rendered: rendered.value, marquee: marquee.value };
    },
    call(name, ...args) {
      const methods = { action, choose, edit, copy, paste, remove, split, operate, setDoorState, double, cancel, run, closePicker: () => picker.value = false, closeEditor: () => editing.value = void 0, closeMenu: () => context.value = void 0, closeClear: () => clearConfirm.value = false };
      const result = methods[name](...args);
      repaint();
      return result;
    },
    update(next) {
      if (next.tool !== void 0 && next.tool !== props.tool) {
        cancel();
        context.value = void 0;
        if (next.tool === "managed") selected.value = [];
      }
      Object.assign(props, next);
      if (next.state) {
        const valid = new Set(next.state.walls.map((w) => w.id));
        selected.value = selected.value.filter((id) => valid.has(id));
      }
      repaint();
    },
    destroy() {
      closed = true;
      abort.abort();
      cancel();
      for (const [name, fn] of listeners2)
        element.removeEventListener(name, fn);
      window.removeEventListener("keydown", keyboard);
    }
  };
}
export {
  wallController
};
