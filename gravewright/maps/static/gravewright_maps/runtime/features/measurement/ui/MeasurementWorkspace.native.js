// features/measurement/ui/MeasurementWorkspace.native.js
import { registerEscapeClose } from "/static/gravewright_web/escape.js";
import { text as gwText } from "../../../shared/config/i18n/text.js";
import { isHex, snapPoint } from "/static/gravewright_maps/hex-grid.js";
import { exactLength, dragMeasure, measureHandles, resizeMeasure, measurePath, summary, unitsPerPixel } from "../model/measurement.js";
import { widget } from "../../../native/widget.js";
var PhRuler = "PhRuler";
var PhX = "PhX";
var MeasurementWorkspace_native_default = widget([{ "tag": "svg", "attrs": { "ref": "root", "class": "measurement-workspace" }, "bind": { "class": "({ 'measurement-workspace--active': active })" }, "events": [{ "event": "pointerdown", "code": "down($event);", "mods": [] }, { "event": "pointermove", "code": "move;", "mods": [] }, { "event": "pointerup", "code": "up;", "mods": [] }, { "event": "pointercancel", "code": "cancel;", "mods": [] }], "children": [{ "tag": "g", "attrs": {}, "bind": { "transform": "(`translate(${viewport.x} ${viewport.y}) scale(${viewport.scale})`)" }, "events": [], "children": [{ "tag": "g", "attrs": {}, "bind": { "key": "(m.id)", "transform": "(`translate(${m.origin.x} ${m.origin.y})`)" }, "events": [], "children": [{ "tag": "g", "attrs": {}, "bind": { "transform": "(`rotate(${m.direction})`)" }, "events": [], "children": [{ "tag": "path", "attrs": { "stroke-linejoin": "round" }, "bind": { "d": "(measurePath(m))", "fill": "(m.kind === 'line' ? 'none' : m.color)", "fill-opacity": "(.16)", "stroke": "(m.color)", "stroke-width": "((selected === m.id ? 2 : 1.5) / viewport.scale)" }, "events": [], "children": [] }, { "tag": "path", "attrs": {}, "bind": { "d": "(`M0 0H${m.length}`)", "stroke": "(m.color)", "stroke-width": "(1 / viewport.scale)", "stroke-dasharray": "(`${5 / viewport.scale} ${3 / viewport.scale}`)" }, "events": [], "children": [], "when": "(m.kind !== 'rect' && !m.points)" }, { "tag": "circle", "attrs": { "class": "measurement-workspace__resize", "role": "button", "tabindex": "0" }, "bind": { "cx": "(h.x)", "cy": "(h.y)", "r": "(6 / viewport.scale)", "stroke": "(m.color)", "stroke-width": "(2 / viewport.scale)", "aria-label": "(h.id === 'spread' ? gwText('Adjust spread') : h.id === 'width' ? gwText('Adjust width') : gwText('Resize measurement'))", "data-measure-handle": "(h.id)" }, "events": [{ "event": "pointerdown", "code": "down($event, m, h.id);", "mods": ["stop"] }, { "event": "keydown", "code": "handleKey($event, m, h);", "mods": ["stop"] }, { "event": "wheel", "code": "wheel($event, m);", "mods": [] }], "children": [], "each": { "names": ["h"], "value": "(measureHandles(m))" }, "when": "(active && selected === m.id && m.canEdit !== false)" }] }, { "tag": "circle", "attrs": { "class": "measurement-workspace__handle", "role": "button" }, "bind": { "r": "(5 / viewport.scale)", "fill": "(m.color)", "stroke": "(selected === m.id ? 'white' : '#171d23')", "stroke-width": "(1.5 / viewport.scale)", "class": "({ 'measurement-workspace__handle--active': active })", "tabindex": "(active ? 0 : -1)", "aria-label": "(gwText('Move {0}', formats.find(f => f.id === m.kind)?.label))" }, "events": [{ "event": "pointerdown", "code": "down($event, m);", "mods": ["stop"] }, { "event": "wheel", "code": "wheel($event, m);", "mods": [] }, { "event": "keydown", "code": "load(m);", "mods": ["enter", "stop"] }], "children": [] }, { "tag": "text", "attrs": { "fill": "white", "stroke": "#111820", "paint-order": "stroke", "font-family": "sans-serif" }, "bind": { "x": "(8 / viewport.scale)", "y": "(-13 / viewport.scale)", "font-size": "(12 / viewport.scale)", "stroke-width": "(3 / viewport.scale)" }, "events": [], "children": [{ "value": "(summary(m, factor, measureUnit, grid))" }] }], "each": { "names": ["m"], "value": "(visible)" } }] }] }, { "tag": "div", "attrs": { "class": "measurement-titles" }, "bind": {}, "events": [], "children": [{ "tag": "div", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "div", "attrs": { "class": "measurement-title", "translate": "no" }, "bind": { "style": "({ transform: `translate(${viewport.x + m.origin.x * viewport.scale + 8}px, ${viewport.y + m.origin.y * viewport.scale - 60}px)` })" }, "events": [{ "event": "pointerdown", "code": "", "mods": ["stop"] }, { "event": "keydown", "code": "", "mods": ["stop"] }, { "event": "wheel", "code": "", "mods": ["stop"] }], "children": [{ "tag": "input", "attrs": { "type": "text", "maxlength": "120", "class": "measurement-title__input" }, "bind": { "value": '(m.title || "")', "aria-label": "(gwText('Measurement title'))", "placeholder": "(gwText('Measurement title'))", "disabled": "(m.canEdit === false)" }, "events": [{ "event": "input", "code": "setTitle(m, $event.target.value);", "mods": [] }, { "event": "focus", "code": "load(m);", "mods": [] }, { "event": "keydown", "code": "$event.target.blur();", "mods": ["enter", "prevent"] }], "children": [], "when": "(active)" }, { "tag": "span", "attrs": { "class": "measurement-title__text" }, "bind": { "title": "(m.title)" }, "events": [], "children": [{ "value": "(m.title)" }], "otherwise": true }], "when": "(m.titleEnabled)" }], "each": { "names": ["m"], "value": "(visible)" } }] }, { "tag": "Teleport", "attrs": { "to": "body" }, "bind": {}, "events": [], "children": [{ "tag": "section", "attrs": { "class": "measure-panel", "ref": "paletteRoot", "data-tool-palette": "", "data-window-key": "measurement-tool", "data-window-top-boundary": ".game-menubar", "role": "dialog", "aria-modal": "false", "data-window-sizing": "content" }, "bind": { "aria-label": "(gwText('Measurement tool'))" }, "events": [{ "event": "pointerdown", "code": "", "mods": ["stop"] }, { "event": "keydown", "code": "", "mods": ["stop"] }], "children": [{ "tag": "header", "attrs": { "class": "measure-panel__header" }, "bind": {}, "events": [], "children": [{ "tag": "strong", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "PhRuler", "attrs": {}, "bind": {}, "events": [], "children": [] }, { "value": "(gwText('Measurement '))" }, { "tag": "small", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(measureValue)" }, { "text": " " }, { "value": "(measureUnit)" }, { "value": "(gwText(' / cell'))" }] }] }, { "tag": "button", "attrs": { "data-window-action": "close" }, "bind": { "aria-label": "(gwText('Close measurement'))" }, "events": [{ "event": "click", "code": "emit('close');", "mods": [] }], "children": [{ "tag": "PhX", "attrs": {}, "bind": {}, "events": [], "children": [] }] }] }, { "tag": "div", "attrs": { "class": "measure-panel__body" }, "bind": {}, "events": [], "children": [{ "tag": "div", "attrs": { "class": "measure-panel__tools" }, "bind": {}, "events": [], "children": [{ "tag": "button", "attrs": {}, "bind": { "key": "(f.id)", "aria-label": "(f.label)", "title": "(f.label)", "aria-pressed": "(kind === f.id)" }, "events": [{ "event": "click", "code": "choose(f.id);", "mods": [] }], "children": [{ "tag": "svg", "attrs": { "viewBox": "0 0 24 24", "aria-hidden": "true" }, "bind": {}, "events": [], "children": [{ "tag": "path", "attrs": { "fill": "none", "stroke": "currentColor", "stroke-width": "1.5", "stroke-linejoin": "round" }, "bind": { "d": "(f.icon)" }, "events": [], "children": [] }] }, { "tag": "span", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(f.label)" }] }], "each": { "names": ["f"], "value": "(formats)" } }] }, { "tag": "div", "attrs": { "class": "measure-panel__options" }, "bind": {}, "events": [], "children": [{ "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "input", "attrs": { "type": "checkbox" }, "bind": {}, "events": [], "children": [], "model": { "path": "(snap)", "mods": [] } }, { "value": "(gwText('Snap to grid'))" }] }, { "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "input", "attrs": { "type": "checkbox" }, "bind": { "disabled": "(current?.canEdit === false)" }, "events": [{ "event": "change", "code": "toggleTitle($event.target.checked);", "mods": [] }], "children": [], "model": { "path": "(titleEnabled)", "mods": [] } }, { "value": "(gwText('Title'))" }] }, { "tag": "input", "attrs": { "type": "color" }, "bind": { "aria-label": "(gwText('Measurement color'))", "disabled": "(current?.canEdit === false)" }, "events": [{ "event": "change", "code": "setColor();", "mods": [] }], "children": [], "model": { "path": "(color)", "mods": [] } }] }, { "tag": "details", "attrs": { "class": "tool-palette-details" }, "bind": {}, "events": [], "children": [{ "tag": "summary", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(gwText('Exact dimensions'))" }] }, { "tag": "form", "attrs": { "class": "measure-panel__form" }, "bind": { "aria-disabled": "(current?.canEdit === false)" }, "events": [{ "event": "submit", "code": "apply;", "mods": ["prevent"] }], "children": [{ "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(kind === 'circle' ? gwText('Radius') : gwText('Length'))" }, { "value": "(measureUnit ? ' (' + measureUnit + ')' : '')" }, { "tag": "input", "attrs": { "type": "number", "min": "0.001", "max": "100000", "step": "any", "required": "" }, "bind": { "disabled": "(current?.canEdit === false)" }, "events": [], "children": [], "model": { "path": "(lengthValue)", "mods": ["number"] } }] }, { "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(gwText('Width'))" }, { "value": "(measureUnit ? ' (' + measureUnit + ')' : '')" }, { "tag": "input", "attrs": { "type": "number", "min": "0.001", "step": "any", "required": "" }, "bind": { "max": "(kind === 'wide-cone' ? lengthValue * .98 : 100000)", "disabled": "(current?.canEdit === false)" }, "events": [], "children": [], "model": { "path": "(widthValue)", "mods": ["number"] } }], "when": "(['rect', 'wide-cone'].includes(kind))" }, { "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(gwText('Spread (\xB0)'))" }, { "tag": "input", "attrs": { "type": "number", "min": "5", "max": "170", "step": "0.1", "required": "" }, "bind": { "disabled": "(current?.canEdit === false)" }, "events": [], "children": [], "model": { "path": "(angle)", "mods": ["number"] } }], "when": "(kind === 'cone')" }, { "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(gwText('Direction (\xB0)'))" }, { "tag": "input", "attrs": { "type": "number", "min": "-360", "max": "360", "step": "any", "required": "" }, "bind": { "disabled": "(current?.canEdit === false)" }, "events": [], "children": [], "model": { "path": "(direction)", "mods": ["number"] } }], "when": "(kind !== 'circle')" }, { "tag": "button", "attrs": { "class": "measure-panel__apply", "type": "submit" }, "bind": { "disabled": "(current?.canEdit === false)" }, "events": [], "children": [{ "value": "(gwText('Apply dimensions'))" }] }] }], "when": "(current && !draft)" }, { "tag": "details", "attrs": { "class": "tool-palette-details" }, "bind": {}, "events": [], "children": [{ "tag": "summary", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(gwText('Spread (\xB0)'))" }] }, { "tag": "label", "attrs": { "class": "measure-panel__angle" }, "bind": {}, "events": [], "children": [{ "value": "(gwText('Cover'))" }, { "text": " " }, { "value": "(angle)" }, { "text": "\xB0" }, { "tag": "input", "attrs": { "type": "range", "min": "5", "max": "170", "step": "5" }, "bind": {}, "events": [], "children": [], "model": { "path": "(angle)", "mods": ["number"] } }] }], "when": "(!current && kind === 'cone')" }, { "tag": "div", "attrs": { "class": "measure-panel__actions" }, "bind": {}, "events": [], "children": [{ "tag": "button", "attrs": {}, "bind": { "disabled": "(!rows.some(r => r.canEdit !== false))" }, "events": [{ "event": "click", "code": "confirmClear ? (rows = rows.filter(r => r.canEdit===false), selected = '', confirmClear = false) : confirmClear = true;", "mods": [] }], "children": [{ "value": "(confirmClear ? gwText('Confirm clearing') : gwText('Clear'))" }] }], "when": "(rows.some(r => r.canEdit !== false))" }] }], "when": "(active)" }] }], (options, { ref, computed, watch, onMounted, onBeforeUnmount, nextTick, defineExpose }) => {
  const HttpClient = options.HttpClient;
  const BlockStateApi = class {
    command(_c, _b, a, b, p) {
      return options.command(a, b, p);
    }
    state() {
      return options.read();
    }
  };
  const props = options.props;
  const emit = options.emit;
  const root = ref(), paletteRoot = ref(), rows = ref([]), draft = ref(), selected = ref(""), kind = ref("line"), color = ref("#e1b466"), snap = ref(false), angle = ref(60), confirmClear = ref(false);
  const titleEnabled = ref(false);
  const lengthValue = ref(5), widthValue = ref(5), direction = ref(0);
  const factor = computed(() => unitsPerPixel(props.cell, props.measureValue));
  const grid = computed(() => ({ type: props.gridType, cell: props.cell, ...props.origin }));
  const current = computed(() => draft.value ?? rows.value.find((m) => m.id === selected.value));
  const visible = computed(() => draft.value ? [...rows.value.filter((r) => r.id !== draft.value.id), draft.value] : rows.value);
  const formats = [{ id: "line", get label() {
    return gwText("Line");
  }, icon: "M3 21L21 3M3 16V21H8M16 3H21V8" }, { id: "circle", get label() {
    return gwText("Circle");
  }, icon: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0 -18" }, { id: "rect", get label() {
    return gwText("Cube / rectangle");
  }, icon: "M3 5H21V19H3Z" }, { id: "cone", get label() {
    return gwText("Triangular cone");
  }, icon: "M3 12L21 3V21Z" }, { id: "wide-cone", get label() {
    return gwText("Wide cone");
  }, icon: "M2 12L15 5A7 7 0 1 1 15 19Z" }];
  let drag, disposed = false, stopEscape = () => {
  };
  function point(e) {
    const b = root.value.getBoundingClientRect();
    let x = (e.clientX - b.left - props.viewport.x) / props.viewport.scale, y = (e.clientY - b.top - props.viewport.y) / props.viewport.scale;
    if (snap.value && !e.altKey) {
      return snapPoint(grid.value, { x, y });
    }
    return { x, y };
  }
  function release() {
    if (drag && root.value?.hasPointerCapture(drag.pointer))
      root.value.releasePointerCapture(drag.pointer);
    drag = void 0;
    draft.value = void 0;
  }
  function cancel() {
    release();
    confirmClear.value = false;
  }
  function load(m) {
    selected.value = m.id;
    kind.value = m.kind;
    lengthValue.value = Number((exactLength(m, grid.value) * factor.value).toFixed(3));
    widthValue.value = Number((m.width * factor.value).toFixed(3));
    angle.value = Number(m.angle.toFixed(1));
    direction.value = Number(((m.direction % 360 + 360) % 360).toFixed(1)) % 360;
    color.value = m.color;
    titleEnabled.value = !!m.titleEnabled;
  }
  function down(e, m, handle) {
    if (!props.active || e.button !== 0 || m?.canEdit === false || !m && rows.value.length >= (props.maxRows || 50))
      return;
    e.preventDefault();
    e.stopPropagation();
    if (drag && !drag.move && !drag.handle && drag.seed.kind === "line") {
      root.value?.setPointerCapture(e.pointerId);
      drag.pointer = e.pointerId;
      move(e);
      return;
    }
    cancel();
    const p = point(e);
    if (m)
      load(m);
    else
      selected.value = "";
    const seed = m ?? { id: crypto.randomUUID(), kind: kind.value, audience: props.audience || "campaign", origin: p, length: 0, width: 0, direction: 0, angle: angle.value, color: color.value, titleEnabled: titleEnabled.value, title: "" };
    if (!m && seed.kind === "line") seed.points = [{ x: 0, y: 0 }];
    drag = { pointer: e.pointerId, start: p, seed, move: !!m && !handle, handle };
    draft.value = { ...seed };
    root.value?.setPointerCapture(e.pointerId);
  }
  function move(e) {
    if (!drag || drag.pointer !== e.pointerId)
      return;
    e.stopPropagation();
    const p = point(e);
    draft.value = drag.handle ? resizeMeasure(drag.seed, p, drag.handle, e.shiftKey, isHex(props.gridType) ? 30 : 45) : drag.move ? { ...drag.seed, origin: { x: drag.seed.origin.x + p.x - drag.start.x, y: drag.seed.origin.y + p.y - drag.start.y } } : dragMeasure(drag.seed, p, e.shiftKey, isHex(props.gridType) ? 30 : 45);
  }
  function up(e) {
    if (!drag || drag.pointer !== e.pointerId)
      return;
    move(e);
    e.stopPropagation();
    const m = draft.value;
    if (e.ctrlKey && !drag.move && !drag.handle && m?.kind === "line") {
      const points = m.points;
      const a = points.at(-2), b = points.at(-1);
      if (Math.hypot(b.x - a.x, b.y - a.y) * props.viewport.scale > 2) drag.seed = m;
      if (root.value?.hasPointerCapture(e.pointerId)) root.value.releasePointerCapture(e.pointerId);
      return;
    }
    release();
    if (m && m.length * props.viewport.scale > 2 && (m.kind !== "rect" || m.width * props.viewport.scale > 2)) {
      rows.value = [...rows.value.filter((r) => r.id !== m.id), m];
      load(m);
    }
  }
  function toggleTitle(enabled) {
    titleEnabled.value = enabled;
    const m = current.value;
    if (!m || m.canEdit === false) return;
    rows.value = rows.value.map((row) => row.id === m.id ? { ...row, titleEnabled: enabled } : row);
  }
  function setColor() {
    const m = current.value;
    if (!m || m.canEdit === false) return;
    rows.value = rows.value.map((row) => row.id === m.id ? { ...row, color: color.value } : row);
  }
  function handleKey(e, m, h) {
    if (!props.active || m.canEdit === false || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    const radians = m.direction * Math.PI / 180, step = (e.shiftKey ? 10 : 1) / props.viewport.scale;
    const p = { x: m.origin.x + h.x * Math.cos(radians) - h.y * Math.sin(radians), y: m.origin.y + h.x * Math.sin(radians) + h.y * Math.cos(radians) };
    p.x += e.key === "ArrowRight" ? step : e.key === "ArrowLeft" ? -step : 0;
    p.y += e.key === "ArrowDown" ? step : e.key === "ArrowUp" ? -step : 0;
    const next = resizeMeasure(m, p, h.id);
    rows.value = rows.value.map((row) => row.id === m.id ? next : row);
    load(next);
  }
  function setTitle(m, value) {
    if (m.canEdit === false) return;
    const title = value.replace(/[\r\n\t]/g, " ").slice(0, 120);
    rows.value = rows.value.map((row) => row.id === m.id ? { ...row, title } : row);
  }
  function choose(id) {
    cancel();
    selected.value = "";
    kind.value = id;
  }
  function apply() {
    const m = current.value;
    if (!m || m.canEdit === false)
      return;
    const l = Number(lengthValue.value), w = Number(widthValue.value), a = Number(angle.value), d = Number(direction.value);
    if (!Number.isFinite(l) || l <= 0 || l > 1e5 || ["rect", "wide-cone"].includes(m.kind) && (!Number.isFinite(w) || w <= 0 || w > 1e5) || !Number.isFinite(a) || a < 5 || a > 170 || !Number.isFinite(d))
      return;
    const crossed = exactLength({ ...m, direction: d }, grid.value) || m.length;
    const next = { ...m, length: m.length * (l / factor.value) / crossed, width: (m.kind === "wide-cone" ? Math.min(w, l * 0.98) : w) / factor.value, angle: a, direction: d % 360, color: color.value };
    if (m.points) next.points = m.points.map((p) => ({ x: p.x * next.length / m.length, y: p.y * next.length / m.length }));
    rows.value = rows.value.map((r) => r.id === m.id ? next : r);
    load(next);
  }
  function wheel(e, m) {
    if (!props.active || m.canEdit === false || drag)
      return;
    e.preventDefault();
    e.stopPropagation();
    const next = { ...m, direction: (m.direction + Math.sign(e.deltaY) * (e.shiftKey ? 15 : 5) + 360) % 360 };
    rows.value = rows.value.map((r) => r.id === m.id ? next : r);
    load(next);
  }
  function remove() {
    if (current.value?.canEdit === false) return;
    rows.value = rows.value.filter((r) => r.id !== selected.value);
    selected.value = "";
  }
  function key(e) {
    if (!props.active || e.target instanceof Element && e.target.closest("input,select,textarea,[contenteditable=true]"))
      return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (drag)
        cancel();
      else
        emit("close");
    } else if (["Delete", "Backspace"].includes(e.key) && selected.value) {
      e.preventDefault();
      e.stopImmediatePropagation();
      remove();
    }
  }
  watch(() => props.active, (active) => {
    stopEscape();
    if (!active) cancel();
    nextTick().then(() => {
      if (!disposed && props.active && paletteRoot.value) stopEscape = registerEscapeClose(paletteRoot.value, () => {
        if (drag) cancel();
        else emit("close");
      });
    });
  }, { immediate: true });
  watch(factor, () => {
    if (current.value)
      load(current.value);
  });
  onMounted(() => {
    window.addEventListener("keydown", key, true);
    window.addEventListener("blur", cancel);
  });
  onBeforeUnmount(() => {
    disposed = true;
    stopEscape();
    cancel();
    window.removeEventListener("keydown", key, true);
    window.removeEventListener("blur", cancel);
  });
  watch(() => props.rows, (value) => {
    if (props.shared && value) rows.value = value;
  }, { deep: true, immediate: true });
  watch(rows, (value) => {
    if (!props.shared || JSON.stringify(value) !== JSON.stringify(props.rows)) emit("change", value);
  }, { deep: true });
  defineExpose({ replace(value) {
    cancel();
    rows.value = value;
  }, editId(id) {
    const row = rows.value.find((r) => r.id === id);
    if (row)
      load(row);
  } });
  return { gwText, PhRuler, PhX, dragMeasure, measureHandles, resizeMeasure, handleKey, setColor, measurePath, summary, unitsPerPixel, root, paletteRoot, rows, draft, selected, kind, color, snap, angle, confirmClear, titleEnabled, toggleTitle, setTitle, lengthValue, widthValue, direction, factor, grid, current, visible, formats, drag, point, release, cancel, load, down, move, up, choose, apply, wheel, remove, key, emit: options.emit };
});
export {
  MeasurementWorkspace_native_default as default
};
