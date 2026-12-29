// features/drawing/ui/DrawingWorkspace.native.js
import { registerEscapeClose } from "/static/gravewright_web/escape.js";
import { text as gwText } from "../../../shared/config/i18n/text.js";
import DirectoryContextMenu from "../../../shared/ui/directory/DirectoryContextMenu.native.js";
import { bounds, rotatedBounds, textLayout, textFontFamily, hit, path, translated } from "../model/drawing.js";
import { openTextEditor } from "./text-editor.js";
import { confirmRemoval, confirmSelectionRemoval } from "/static/gravewright_table/form-modal.js";
import { changedRows, createSharedRows } from "../../../shared/lib/shared-rows.js";
import { widget } from "../../../native/widget.js";
var PhCursor = "PhCursor";
var PhPencilSimple = "PhPencilSimple";
var PhLineSegment = "PhLineSegment";
var PhArrowUpRight = "PhArrowUpRight";
var PhRectangle = "PhRectangle";
var PhCircle = "PhCircle";
var PhTextT = "PhTextT";
var PhEraser = "PhEraser";
var PhArrowCounterClockwise = "PhArrowCounterClockwise";
var PhArrowClockwise = "PhArrowClockwise";
var PhTrash = "PhTrash";
var PhCopy = "PhCopy";
var PhClipboard = "PhClipboard";
var PhX = "PhX";
var DrawingWorkspace_native_default = widget([{ "tag": "svg", "attrs": { "ref": "root", "class": "drawing-workspace" }, "bind": { "class": "({ 'drawing-workspace--busy': busy, 'drawing-workspace--select': tool === 'select', 'drawing-workspace--text': tool === 'text' })" }, "events": [{ "event": "pointerdown", "code": "down;", "mods": [] }, { "event": "pointermove", "code": "move;", "mods": [] }, { "event": "pointerup", "code": "up;", "mods": [] }, { "event": "pointercancel", "code": "cancel;", "mods": [] }, { "event": "contextmenu", "code": "menu;", "mods": [] }, { "event": "dblclick", "code": "doubleClick;", "mods": [] }], "children": [{ "tag": "g", "attrs": {}, "bind": { "transform": "(`translate(${viewport.x} ${viewport.y}) scale(${viewport.scale})`)" }, "events": [], "children": [{ "tag": "g", "attrs": {}, "bind": { "key": "(row.id)", "opacity": "(row.opacity * (gm && row.audience === 'gm' ? .55 : 1))", "transform": "(`rotate(${row.rotation ?? 0} ${row.points[0].x} ${row.points[0].y})`)", "visibility": "(editingId === row.id ? 'hidden' : 'visible')" }, "events": [], "children": [{ "tag": "g", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "rect", "attrs": {}, "bind": { "x": "(row.points[0].x)", "y": "(row.points[0].y)", "width": "(textLayout(row).width)", "height": "(textLayout(row).height)", "fill": "(row.textBackground || 'none')", "fill-opacity": "(row.textBackgroundOpacity ?? .7)" }, "events": [], "children": [] }, { "tag": "text", "attrs": { "dominant-baseline": "alphabetic", "style": "white-space:pre;paint-order:stroke fill;stroke-linejoin:round" }, "bind": { "fill": "(row.color)", "font-size": "(row.fontSize)", "font-family": "(textFontFamily(row))", "font-weight": "(row.fontWeight || 'normal')", "font-style": "(row.fontStyle || 'normal')", "text-anchor": "(row.textAlign === 'center' ? 'middle' : row.textAlign === 'right' ? 'end' : 'start')", "stroke": "(row.textOutline || 'none')", "stroke-width": "(row.textOutlineWidth || 0)" }, "events": [], "children": [{ "tag": "tspan", "attrs": {}, "bind": { "x": "(row.points[0].x + (row.textAlign === 'center' ? textLayout(row).width / 2 : row.textAlign === 'right' ? textLayout(row).width : 0))", "y": "(row.points[0].y + textLayout(row).baseline + index * textLayout(row).lineHeight)" }, "events": [], "children": [{ "value": "(line)" }], "each": { "names": ["line", "index"], "value": "(textLayout(row).lines)" } }] }], "when": "(row.kind === 'text')" }, { "tag": "path", "attrs": { "stroke-linecap": "round", "stroke-linejoin": "round" }, "bind": { "d": "(path(row))", "stroke": "(row.color)", "stroke-width": "(row.width)", "fill": "(['rect', 'ellipse'].includes(row.kind) ? row.fill : 'none')" }, "events": [], "children": [], "otherwise": true }, { "tag": "rect", "attrs": { "fill": "none", "stroke": "#e1b466" }, "bind": { "stroke-width": "(1 / viewport.scale)", "stroke-dasharray": "(`${5 / viewport.scale} ${3 / viewport.scale}`)" }, "events": [], "children": [], "when": "(selected.includes(row.id))", "spread": "(bounds(row))" }], "each": { "names": ["row"], "value": "(visible)" } }, { "tag": "rect", "attrs": { "fill": "#e1b46622", "stroke": "#e1b466" }, "bind": { "x": "(Math.min(marquee.a.x, marquee.b.x))", "y": "(Math.min(marquee.a.y, marquee.b.y))", "width": "(Math.abs(marquee.b.x - marquee.a.x))", "height": "(Math.abs(marquee.b.y - marquee.a.y))", "stroke-width": "(1 / viewport.scale)" }, "events": [], "children": [], "when": "(marquee)" }] }] }, { "tag": "Teleport", "attrs": { "to": "body" }, "bind": {}, "events": [], "children": [{ "tag": "section", "attrs": { "class": "drawing-paint", "ref": "paletteRoot", "data-tool-palette": "", "data-window-key": "drawing-tool", "data-window-top-boundary": ".game-menubar", "aria-label": "Mini Paint", "role": "dialog", "aria-modal": "false", "data-window-sizing": "content" }, "bind": {}, "events": [{ "event": "pointerdown", "code": "", "mods": ["stop"] }, { "event": "keydown", "code": "", "mods": ["stop"] }], "children": [{ "tag": "header", "attrs": { "class": "drawing-paint__header" }, "bind": {}, "events": [], "children": [{ "tag": "strong", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "PhPencilSimple", "attrs": {}, "bind": {}, "events": [], "children": [] }, { "text": "Mini Paint " }, { "tag": "small", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(audience === 'gm' ? gwText('GM only') : gwText('Table'))" }] }] }, { "tag": "button", "attrs": { "data-window-action": "close" }, "bind": { "aria-label": "(gwText('Close drawing'))", "title": "(gwText('Close drawing'))" }, "events": [{ "event": "click", "code": "close;", "mods": [] }], "children": [{ "tag": "PhX", "attrs": {}, "bind": {}, "events": [], "children": [] }] }] }, { "tag": "fieldset", "attrs": { "class": "drawing-paint__body" }, "bind": {}, "events": [], "children": [{ "tag": "div", "attrs": { "class": "drawing-paint__tools" }, "bind": {}, "events": [], "children": [{ "tag": "button", "attrs": {}, "bind": { "key": "(item.id)", "title": "(item.label)", "aria-label": "(item.label)", "aria-pressed": "(tool === item.id)" }, "events": [{ "event": "click", "code": "choose(item.id);", "mods": [] }], "children": [{ "tag": "component", "attrs": { "weight": "duotone" }, "bind": { "is": "(item.icon)" }, "events": [], "children": [] }], "each": { "names": ["item"], "value": "(tools)" } }] }, { "tag": "div", "attrs": { "class": "drawing-paint__palette" }, "bind": {}, "events": [], "children": [{ "tag": "button", "attrs": {}, "bind": { "key": "(swatch)", "style": "({ background: swatch })", "aria-label": "(gwText('Color {0}', swatch))", "aria-pressed": "(color === swatch)" }, "events": [{ "event": "click", "code": "color = swatch; styleSelection();", "mods": [] }], "children": [], "each": { "names": ["swatch"], "value": "(palette)" } }, { "tag": "label", "attrs": {}, "bind": { "title": "(gwText('Custom color'))" }, "events": [], "children": [{ "tag": "input", "attrs": { "type": "color" }, "bind": { "aria-label": "(gwText('Stroke color'))" }, "events": [{ "event": "change", "code": "styleSelection();", "mods": [] }], "children": [], "model": { "path": "(color)", "mods": [] } }] }], "when": "(paintControls)" }, { "tag": "div", "attrs": { "class": "drawing-paint__settings" }, "bind": {}, "events": [], "children": [{ "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(gwText('Stroke '))" }, { "tag": "input", "attrs": { "type": "range", "min": "1", "max": "64" }, "bind": {}, "events": [{ "event": "change", "code": "styleSelection();", "mods": [] }], "children": [], "model": { "path": "(width)", "mods": ["number"] } }, { "tag": "output", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(width)" }, { "text": " px" }] }], "when": "(strokeControls)" }], "when": "(paintControls)" }, { "tag": "details", "attrs": { "class": "tool-palette-details" }, "bind": {}, "events": [], "children": [{ "tag": "summary", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(gwText('Appearance'))" }] }, { "tag": "div", "attrs": { "class": "tool-palette-details__body" }, "bind": {}, "events": [], "children": [{ "tag": "div", "attrs": { "class": "drawing-paint__settings" }, "bind": {}, "events": [], "children": [{ "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(gwText('Opacity '))" }, { "tag": "input", "attrs": { "type": "range", "min": "0.05", "max": "1", "step": "0.05" }, "bind": {}, "events": [{ "event": "change", "code": "styleSelection();", "mods": [] }], "children": [], "model": { "path": "(opacity)", "mods": ["number"] } }, { "tag": "output", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(Math.round(opacity * 100))" }, { "text": "%" }] }] }] }, { "tag": "div", "attrs": { "class": "drawing-paint__fill" }, "bind": {}, "events": [], "children": [{ "tag": "label", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "input", "attrs": { "type": "checkbox" }, "bind": {}, "events": [{ "event": "change", "code": "styleSelection();", "mods": [] }], "children": [], "model": { "path": "(filled)", "mods": [] } }, { "value": "(gwText('Fill shapes'))" }] }, { "tag": "input", "attrs": { "type": "color" }, "bind": { "aria-label": "(gwText('Fill color'))", "disabled": "(!filled)" }, "events": [{ "event": "change", "code": "styleSelection();", "mods": [] }], "children": [], "model": { "path": "(fill)", "mods": [] } }], "when": "(shapeControls)" }] }], "when": "(paintControls)" }, { "tag": "button", "attrs": { "class": "drawing-paint__edit-text" }, "bind": {}, "events": [{ "event": "click", "code": "editSelectedText();", "mods": [] }], "children": [{ "value": "(gwText('Edit text on map'))" }], "when": "(selected.length === 1 && rows.some(r => selected.includes(r.id) && r.kind === 'text'))" }, { "tag": "div", "attrs": { "class": "drawing-paint__actions" }, "bind": {}, "events": [], "children": [{ "tag": "button", "attrs": {}, "bind": { "disabled": "(!undo.length)", "title": "(gwText('Undo (Ctrl+Z)'))", "aria-label": "(gwText('Undo'))" }, "events": [{ "event": "click", "code": "history('undo');", "mods": [] }], "children": [{ "tag": "PhArrowCounterClockwise", "attrs": {}, "bind": {}, "events": [], "children": [] }] }, { "tag": "button", "attrs": {}, "bind": { "disabled": "(!redo.length)", "title": "(gwText('Redo (Ctrl+Shift+Z)'))", "aria-label": "(gwText('Redo'))" }, "events": [{ "event": "click", "code": "history('redo');", "mods": [] }], "children": [{ "tag": "PhArrowClockwise", "attrs": {}, "bind": {}, "events": [], "children": [] }] }, { "tag": "button", "attrs": {}, "bind": { "disabled": "(!selected.length)", "title": "(gwText('Copy selection'))", "aria-label": "(gwText('Copy selection'))" }, "events": [{ "event": "click", "code": "copy;", "mods": [] }], "children": [{ "tag": "PhCopy", "attrs": {}, "bind": {}, "events": [], "children": [] }] }, { "tag": "button", "attrs": {}, "bind": { "title": "(gwText('Paste copy'))", "aria-label": "(gwText('Paste copy'))", "disabled": "(!clipboard.length)" }, "events": [{ "event": "click", "code": "paste;", "mods": [] }], "children": [{ "tag": "PhClipboard", "attrs": {}, "bind": {}, "events": [], "children": [] }] }, { "tag": "button", "attrs": { "class": "drawing-paint__delete" }, "bind": { "disabled": "(!selected.length)", "title": "(gwText('Delete selection'))", "aria-label": "(gwText('Delete selection'))" }, "events": [{ "event": "click", "code": "remove;", "mods": [] }], "children": [{ "tag": "PhTrash", "attrs": {}, "bind": {}, "events": [], "children": [] }, { "value": "(gwText('Delete selection'))" }], "when": "(selected.length)" }] }, { "tag": "div", "attrs": { "class": "drawing-paint__footer" }, "bind": {}, "events": [], "children": [{ "tag": "button", "attrs": { "class": "drawing-paint__clear" }, "bind": { "disabled": "(!rows.some(editable))" }, "events": [{ "event": "click", "code": "clearDrawings;", "mods": [] }], "children": [{ "value": "(gwText('Clear drawings'))" }] }] }] }, { "tag": "p", "attrs": { "class": "drawing-paint__hint" }, "bind": { "role": "(error ? 'alert' : 'status')" }, "events": [], "children": [{ "value": "(error || gwText('Saving\u2026'))" }], "when": "(error || busy)" }] }, { "tag": "DirectoryContextMenu", "attrs": {}, "bind": { "x": "(context.x)", "y": "(context.y)" }, "events": [{ "event": "close", "code": "context = undefined;", "mods": [] }], "children": [{ "tag": "button", "attrs": {}, "bind": {}, "events": [{ "event": "click", "code": "copy;", "mods": [] }], "children": [{ "tag": "PhCopy", "attrs": {}, "bind": {}, "events": [], "children": [] }, { "value": "(gwText('Copy'))" }] }, { "tag": "button", "attrs": {}, "bind": {}, "events": [{ "event": "click", "code": "paste;", "mods": [] }], "children": [{ "tag": "PhClipboard", "attrs": {}, "bind": {}, "events": [], "children": [] }, { "value": "(gwText('Paste'))" }] }, { "tag": "button", "attrs": {}, "bind": {}, "events": [{ "event": "click", "code": "remove;", "mods": [] }], "children": [{ "tag": "PhTrash", "attrs": {}, "bind": {}, "events": [], "children": [] }, { "value": "(gwText('Delete selection'))" }] }], "when": "(context)" }] }], (options, { ref, computed, watch, onMounted, onBeforeUnmount, nextTick, defineExpose }) => {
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
  const abort = new AbortController(), api = new BlockStateApi(new HttpClient(void 0, () => abort.signal));
  const root = ref(), paletteRoot = ref(), tool = ref("pen");
  let stopEscape = () => {
  };
  const rows = ref([]), version = ref(0), selected = ref([]), draft = ref(), marquee = ref();
  const color = ref("#e1b466"), fill = ref("#e1b466"), filled = ref(false), width = ref(3), opacity = ref(1), fontSize = ref(21), text = ref("");
  const busy = ref(false), error = ref(""), context = ref(), editingId = ref();
  let editor, editingBefore, clearModal;
  const selectedRows = computed(() => rows.value.filter((r) => selected.value.includes(r.id) && editable(r)));
  const paintControls = computed(() => !["text", "erase"].includes(tool.value) && (tool.value !== "select" || selectedRows.value.some((r) => r.kind !== "text")));
  const strokeControls = computed(() => paintControls.value);
  const shapeControls = computed(() => ["rect", "ellipse"].includes(tool.value) || tool.value === "select" && selectedRows.value.some((r) => ["rect", "ellipse"].includes(r.kind)));
  const undo = ref([]), redo = ref([]);
  const clipboard = ref([]);
  let drag;
  const tools = [{ id: "select", get label() {
    return gwText("Select and move");
  }, icon: PhCursor }, { id: "pen", get label() {
    return gwText("Brush");
  }, icon: PhPencilSimple }, { id: "line", get label() {
    return gwText("Line");
  }, icon: PhLineSegment }, { id: "arrow", get label() {
    return gwText("Arrow");
  }, icon: PhArrowUpRight }, { id: "rect", get label() {
    return gwText("Rectangle");
  }, icon: PhRectangle }, { id: "ellipse", get label() {
    return gwText("Ellipse");
  }, icon: PhCircle }, { id: "text", get label() {
    return gwText("Text");
  }, icon: PhTextT }, { id: "erase", get label() {
    return gwText("Stroke eraser");
  }, icon: PhEraser }];
  const palette = ["#ffffff", "#171d23", "#e1b466", "#ef5350", "#ff9800", "#fdd835", "#66bb6a", "#26c6da", "#42a5f5", "#ab47bc"];
  const visible = computed(() => draft.value ? [...rows.value, draft.value] : rows.value);
  const editable = (r) => r.audience === props.audience && r.canEdit !== false;
  const copyRows = (list) => list.map((r) => ({ ...r, points: r.points.map((p) => ({ ...p })) }));
  function point(e) {
    const b = root.value.getBoundingClientRect();
    return { x: (e.clientX - b.left - props.viewport.x) / props.viewport.scale, y: (e.clientY - b.top - props.viewport.y) / props.viewport.scale };
  }
  function pick(p) {
    return [...rows.value].reverse().find((r) => editable(r) && hit(r, p, 5 / props.viewport.scale));
  }
  function release() {
    if (drag && root.value?.hasPointerCapture(drag.pointer))
      root.value.releasePointerCapture(drag.pointer);
    drag = void 0;
    draft.value = void 0;
    marquee.value = void 0;
    if (remote) {
      const list = remote;
      remote = void 0;
      show(list);
    }
  }
  function cancel() {
    if (drag)
      rows.value = drag.before;
    release();
  }
  let remote;
  function show(list) {
    if (editor && editingBefore && !list.some((r) => r.id === editingBefore.id && r.version === editingBefore.version && editable(r))) {
      editor.cancel();
      error.value = gwText("This drawing changed elsewhere. Open it again to edit.");
    }
    rows.value = list;
    const ids = new Set(list.map((r) => r.id));
    selected.value = selected.value.filter((id) => ids.has(id));
  }
  const shared = createSharedRows({
    save: async (patch) => {
      busy.value = true;
      try {
        return await api.command(props.containerId, props.blockId, "drawings", "patch", patch);
      } finally {
        if (!abort.signal.aborted)
          busy.value = false;
      }
    },
    refresh: async () => (await api.state()).drawings ?? { version: 0, rows: [] },
    render: (list) => {
      if (drag)
        remote = list;
      else
        show(list);
    },
    error: () => {
      if (abort.signal.aborted)
        return;
      error.value = gwText("Could not save. The scene will refresh; try again.");
      undo.value = [];
      redo.value = [];
    }
  });
  watch(() => props.document, (doc) => {
    if (!doc)
      return;
    version.value = doc.version ?? 0;
    shared.update(copyRows(doc.rows ?? []), doc.version ?? 0);
  }, { immediate: true });
  function save(next, before = copyRows(rows.value), history2 = "normal") {
    error.value = "";
    context.value = void 0;
    const change = changedRows(before, next);
    const allowed = new Set(change.undo.filter(([, row]) => !row || row.canEdit !== false).map(([id]) => id));
    change.undo = change.undo.filter(([id]) => allowed.has(id));
    change.redo = change.redo.filter(([id]) => allowed.has(id));
    if (!change.redo.length)
      return;
    if (history2 === "normal") {
      undo.value = [...undo.value.slice(-29), change];
      redo.value = [];
    }
    shared.apply(change.redo);
  }
  function create(p) {
    return { id: crypto.randomUUID(), kind: tool.value, audience: props.audience, points: [p], color: color.value, fill: filled.value ? fill.value : "none", width: width.value, opacity: opacity.value, fontSize: fontSize.value, text: text.value };
  }
  function down(e) {
    if (e.button !== 0)
      return;
    editor?.commit();
    if (editor) return;
    e.preventDefault();
    e.stopPropagation();
    context.value = void 0;
    const p = point(e), row = pick(p), before = copyRows(rows.value);
    if (tool.value === "text") {
      startText(row?.kind === "text" ? row : { ...create(p), text: "", textWidth: 240 });
      return;
    }
    if (tool.value === "select") {
      if (row) {
        selected.value = e.shiftKey ? selected.value.includes(row.id) ? selected.value.filter((id) => id !== row.id) : [...selected.value, row.id] : selected.value.includes(row.id) ? selected.value : [row.id];
      } else {
        if (!e.shiftKey)
          selected.value = [];
        marquee.value = { a: p, b: p };
      }
    } else if (tool.value === "erase") {
      if (row)
        rows.value = rows.value.filter((r) => r.id !== row.id);
    } else {
      selected.value = [];
      draft.value = create(p);
    }
    if (row && tool.value === "select") loadStyle(row);
    drag = { pointer: e.pointerId, start: p, before, mode: tool.value, ids: [...selected.value] };
    root.value?.setPointerCapture(e.pointerId);
  }
  function move(e) {
    if (!drag || drag.pointer !== e.pointerId)
      return;
    e.stopPropagation();
    let p = point(e);
    const a = drag.start;
    if (drag.mode === "select") {
      if (marquee.value)
        marquee.value.b = p;
      else
        rows.value = drag.before.map((r) => drag.ids.includes(r.id) ? translated(r, p.x - a.x, p.y - a.y) : r);
    } else if (drag.mode === "erase") {
      const row = pick(p);
      if (row)
        rows.value = rows.value.filter((r) => r.id !== row.id);
    } else if (draft.value) {
      if (draft.value.kind === "pen") {
        const last = draft.value.points.at(-1);
        if (draft.value.points.length < 4096 && Math.hypot(p.x - last.x, p.y - last.y) >= 1 / props.viewport.scale)
          draft.value.points.push(p);
      } else {
        if (e.shiftKey) {
          const dx = p.x - a.x, dy = p.y - a.y;
          if (["rect", "ellipse"].includes(draft.value.kind)) {
            const size = Math.max(Math.abs(dx), Math.abs(dy));
            p = { x: a.x + Math.sign(dx || 1) * size, y: a.y + Math.sign(dy || 1) * size };
          } else {
            const angle = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * Math.PI / 4, len = Math.hypot(dx, dy);
            p = { x: a.x + Math.cos(angle) * len, y: a.y + Math.sin(angle) * len };
          }
        }
        draft.value.points = [a, p];
      }
    }
  }
  function up(e) {
    if (!drag || drag.pointer !== e.pointerId)
      return;
    move(e);
    e.stopPropagation();
    const before = drag.before;
    if (marquee.value) {
      const { a, b } = marquee.value;
      selected.value = [.../* @__PURE__ */ new Set([...selected.value, ...rows.value.filter((r) => {
        const box = rotatedBounds(r);
        return editable(r) && box.x >= Math.min(a.x, b.x) && box.y >= Math.min(a.y, b.y) && box.x + box.width <= Math.max(a.x, b.x) && box.y + box.height <= Math.max(a.y, b.y);
      }).map((r) => r.id)])];
      release();
      return;
    }
    if (draft.value && !["pen", "text"].includes(draft.value.kind) && draft.value.points.length < 2) {
      release();
      return;
    }
    const next = draft.value ? [...rows.value, copyRows([draft.value])[0]] : copyRows(rows.value);
    release();
    if (JSON.stringify(before) !== JSON.stringify(next))
      void save(next, before);
  }
  function choose(id) {
    editor?.commit();
    if (editor) return;
    cancel();
    if (id !== "select") selected.value = [];
    tool.value = id;
    context.value = void 0;
    error.value = "";
  }
  function remove() {
    editor?.commit();
    if (editor) return;
    const ids = new Set(rows.value.filter((r) => selected.value.includes(r.id) && editable(r)).map((r) => r.id));
    context.value = void 0;
    if (!ids.size) return;
    confirmSelectionRemoval(ids.size, () => {
      void save(rows.value.filter((r) => !ids.has(r.id) || !editable(r)));
      selected.value = [];
    }, "Delete selection");
  }
  function copy() {
    editor?.commit();
    if (editor) return;
    clipboard.value = copyRows(rows.value.filter((r) => selected.value.includes(r.id)));
    context.value = void 0;
  }
  function paste() {
    editor?.commit();
    if (editor) return;
    if (!clipboard.value.length)
      return;
    const added = clipboard.value.map(({ version: version2, canEdit, owner, ...r }) => ({ ...translated(r, 21, 21), id: crypto.randomUUID(), audience: props.audience }));
    void save([...rows.value, ...added]);
    selected.value = added.map((r) => r.id);
  }
  function history(direction) {
    editor?.commit();
    if (editor) return;
    cancel();
    const entry = (direction === "undo" ? undo.value : redo.value).at(-1);
    if (!entry)
      return;
    selected.value = [];
    error.value = "";
    if (direction === "undo") {
      undo.value = undo.value.slice(0, -1);
      redo.value = [...redo.value, entry];
    } else {
      redo.value = redo.value.slice(0, -1);
      undo.value = [...undo.value, entry];
    }
    shared.apply(direction === "undo" ? entry.undo : entry.redo);
  }
  function loadStyle(row) {
    color.value = row.color;
    fill.value = row.fill === "none" ? row.color : row.fill;
    filled.value = row.fill !== "none";
    width.value = row.width;
    opacity.value = row.opacity;
    fontSize.value = row.fontSize;
  }
  function styleSelection() {
    if (!selected.value.length || editor) return;
    void save(rows.value.map((r) => selected.value.includes(r.id) && editable(r) ? {
      ...r,
      color: color.value,
      width: width.value,
      opacity: opacity.value,
      fill: ["rect", "ellipse"].includes(r.kind) ? filled.value ? fill.value : "none" : r.fill
    } : r));
  }
  function startText(row) {
    editor?.commit();
    if (editor) return;
    cancel();
    const existing = rows.value.find((r) => r.id === row.id);
    if (existing && !editable(existing)) return;
    editingBefore = existing ? copyRows([existing])[0] : void 0;
    editingId.value = row.id;
    selected.value = existing ? [row.id] : [];
    loadStyle(row);
    error.value = "";
    editor = openTextEditor({
      row: copyRows([row])[0],
      viewport: () => ({ ...props.viewport, left: root.value.getBoundingClientRect().left, top: root.value.getBoundingClientRect().top }),
      onPreview() {
      },
      onCommit(next) {
        editor = void 0;
        editingId.value = void 0;
        editingBefore = void 0;
        if (!next.text.trim()) return;
        const found = rows.value.find((r) => r.id === next.id);
        if (found && !editable(found)) return;
        save(found ? rows.value.map((r) => r.id === next.id ? { ...next, version: r.version } : r) : [...rows.value, next]);
        selected.value = [next.id];
        tool.value = "select";
        loadStyle(next);
      },
      onCancel() {
        editor = void 0;
        editingId.value = void 0;
        editingBefore = void 0;
      }
    });
  }
  function editSelectedText() {
    const row = selectedRows.value.find((r) => r.kind === "text");
    if (row) startText(row);
  }
  function edit(e, row) {
    if (!["select", "text"].includes(tool.value) || !editable(row)) return;
    e.preventDefault();
    e.stopPropagation();
    selected.value = [row.id];
    if (row.kind === "text") startText(row);
    else {
      tool.value = "select";
      loadStyle(row);
    }
  }
  function clearDrawings() {
    editor?.commit();
    if (editor) return;
    cancel();
    const ids = new Set(rows.value.filter(editable).map((r) => r.id));
    if (!ids.size || clearModal) return;
    clearModal = confirmRemoval({ title: "Clear drawings", submitLabel: "Clear drawings", text: gwText(props.gm ? "Remove {0} drawings from this layer? You can undo this action." : "Remove your {0} drawings from this layer? Other players\u2019 drawings will stay. You can undo this action.", ids.size), action: () => {
      save(rows.value.filter((r) => !ids.has(r.id) || !editable(r)));
      selected.value = [];
    } });
    clearModal?.addEventListener("close", () => {
      clearModal = void 0;
    }, { once: true });
  }
  function close() {
    editor?.commit();
    if (editor) return;
    emit("close");
  }
  watch(() => props.viewport, () => editor?.updateViewport());
  watch(() => props.audience, () => {
    editor?.cancel();
    cancel();
    selected.value = [];
  });
  function doubleClick(e) {
    const row = pick(point(e));
    if (row) edit(e, row);
  }
  function menu(e) {
    const row = pick(point(e));
    if (!row)
      return;
    e.preventDefault();
    e.stopPropagation();
    if (!selected.value.includes(row.id))
      selected.value = [row.id];
    context.value = { x: e.clientX, y: e.clientY };
  }
  function key(e) {
    if (editor || document.querySelector(".ownership-modal-overlay:not([hidden])")) return;
    if (e.target instanceof Element && e.target.closest("input,textarea,select,[contenteditable=true]"))
      return;
    const mod = e.ctrlKey || e.metaKey;
    const handled = e.key === "Escape" || ["Delete", "Backspace"].includes(e.key) && selected.value.length || mod && ["z", "y", "c", "v", "a"].includes(e.key.toLowerCase());
    if (!handled)
      return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (e.key === "Escape") escapeTool();
    else if (["Delete", "Backspace"].includes(e.key))
      remove();
    else if (e.key.toLowerCase() === "z")
      history(e.shiftKey ? "redo" : "undo");
    else if (e.key.toLowerCase() === "y")
      history("redo");
    else if (e.key.toLowerCase() === "c")
      copy();
    else if (e.key.toLowerCase() === "v")
      paste();
    else
      selected.value = rows.value.filter(editable).map((r) => r.id);
  }
  function escapeTool() {
    if (editor) editor.cancel();
    else if (drag) cancel();
    else if (selected.value.length) selected.value = [];
    else emit("close");
  }
  onMounted(() => {
    stopEscape = registerEscapeClose(paletteRoot.value, escapeTool);
    window.addEventListener("keydown", key, true);
    window.addEventListener("blur", cancel);
  });
  onBeforeUnmount(() => {
    stopEscape();
    editor?.destroy();
    clearModal?.close(true);
    cancel();
    shared.destroy();
    abort.abort();
    window.removeEventListener("keydown", key, true);
    window.removeEventListener("blur", cancel);
  });
  defineExpose({ editId(id) {
    const row = rows.value.find((r) => r.id === id);
    if (row) {
      choose("select");
      edit(new MouseEvent("dblclick"), row);
    }
  } });
  return { gwText, PhCursor, PhPencilSimple, PhLineSegment, PhArrowUpRight, PhRectangle, PhCircle, PhTextT, PhEraser, PhArrowCounterClockwise, PhArrowClockwise, PhTrash, PhCopy, PhClipboard, PhX, BlockStateApi, HttpClient, DirectoryContextMenu, bounds, rotatedBounds, textLayout, textFontFamily, hit, path, translated, changedRows, createSharedRows, shared, show, root, paletteRoot, tool, rows, version, selected, draft, marquee, color, fill, filled, width, opacity, fontSize, text, busy, error, editingId, paintControls, strokeControls, shapeControls, context, undo, redo, clipboard, drag, tools, palette, visible, editable, copyRows, point, pick, release, cancel, save, create, down, move, up, choose, remove, copy, paste, history, styleSelection, edit, editSelectedText, clearDrawings, close, doubleClick, menu, key, emit: options.emit };
});
export {
  DrawingWorkspace_native_default as default
};
