// features/selection/ui/selection-workspace.js
import { openFormModal, modalText } from "/static/gravewright_table/form-modal.js";
import { sceneObjects, hit, corners, centerOf, rotationCenter, transformedPoint } from "../model/objects.js";
import { applySelection, transformMeasures } from "../model/selection-commands.js";
import { effects, translatedCopies } from "../../effects/model/effects.js";
import { resizeImage } from "../../images/model/image-transform.js";
import { previewBoardImage } from "../../images/model/image-preview.js";
import { resizeLight } from "../../lighting/model/light-resize.js";
import { text as gwText } from "../../../shared/config/i18n/text.js";
import { isGMImage, canMoveImageToGame } from "../../images/model/image-layer.js";
import { objectInSelectionWorkspace } from "../model/selection-scope.js";
function createSelection(surface, board, map, gm, api, stateAPI, measurements) {
  const abort = new AbortController(), signal = abort.signal, svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.classList.add("selection-workspace");
  svg.setAttribute("aria-label", "Scene object selection");
  surface.append(svg);
  const notice = document.createElement("p");
  notice.className = "selection-workspace__error";
  notice.hidden = true;
  surface.append(notice);
  let state = api.state, selected = [], drag, preview, resizePreview, rangePreview, rangeFrame, busy = false, menu, dialog, timer, pingTimer, clipboard = [], lastPoint = { x: 0, y: 0 };
  const soundUnit = () => cell() / (map.measureValue || 1);
  const soundRadius = (value) => Math.max(0.01, Math.min(1e6, Math.round(value * 100) / 100));
  const cell = () => map.gridSize * map.imageScale, origin = () => ({ x: (map.gridOffsetX || 0) * map.imageScale, y: (map.gridOffsetY || 0) * map.imageScale });
  const active = () => stateAPI.getPath("_tool") === "select" && stateAPI.getPath("_layer") !== "walls" && !document.querySelector(".grid-calibration-panel") && document.querySelector("#table-workspace")?.dataset.role !== "streamer";
  const scope = () => `${stateAPI.getPath("_layer") || "game"}:${stateAPI.getPath("_tool")}`;
  let selectionScope = scope();
  const inWorkspace = (o) => objectInSelectionWorkspace(o, stateAPI.getPath("_layer") || "game");
  const all = () => sceneObjects(state, window.gravewrightTokenState?.tokens || [], cell(), gm, measurements.rows(), origin()).filter(inWorkspace);
  const chosen = () => all().filter((o) => selected.includes(o.key));
  const mixed = () => chosen().some((o) => o.kind !== "token");
  const point = (e) => {
    const b = surface.getBoundingClientRect(), v = board.viewport();
    return { x: (e.clientX - b.left - v.x) / v.scale, y: (e.clientY - b.top - v.y) / v.scale };
  };
  const pick = (p) => all().reverse().find((o) => hit(o, p, 5 / board.viewport().scale));
  const stop = (e) => {
    e.preventDefault();
    e.stopImmediatePropagation();
  };
  function node(tag, attrs) {
    const n = document.createElementNS(svg.namespaceURI, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  }
  function paint() {
    svg.replaceChildren();
    if (!active()) return;
    const v = board.viewport();
    if (!v) return;
    const group = node("g", { transform: `translate(${v.x} ${v.y}) scale(${v.scale})` });
    svg.append(group);
    for (const o of all().filter((o2) => ["light", "particle", "shader", "sound"].includes(o2.kind))) group.append(node("circle", { cx: o.x, cy: o.y, r: 5 / v.scale, fill: o.kind === "sound" ? "#65c9b8" : "#cda5e8" }));
    for (const original of chosen()) {
      if (original.kind === "token") continue;
      if (gm && ["light", "sound"].includes(original.kind) && selected.length === 1) {
        const source = rangePreview?.id === original.id ? rangePreview : original.data, isLight = original.kind === "light", radius = isLight ? source.dim_radius : source.radius, unit = isLight ? cell() : soundUnit(), kind = original.kind;
        if (radius > 0) {
          const at = preview ? transformedPoint(original, preview.center, preview.dx, preview.dy, preview.angle) : original, r = radius * unit;
          group.append(node("circle", { cx: at.x, cy: at.y, r, fill: "none", stroke: "#ffe29a", "stroke-width": 2 / v.scale, "pointer-events": "none", [`data-${kind}-range`]: original.id }));
          group.append(node("circle", { cx: at.x, cy: at.y, r, fill: "none", stroke: "transparent", "stroke-width": 14 / v.scale, "pointer-events": "stroke", cursor: "ew-resize", [`data-${kind}-resize`]: original.id, "data-radius-resize": kind }));
          const handle = node("circle", { cx: at.x + r, cy: at.y, r: 6 / v.scale, fill: "#e9c46a", stroke: "#171d23", "stroke-width": 2 / v.scale, "pointer-events": "all", cursor: "ew-resize", tabindex: 0, role: "slider", "aria-label": gwText(isLight ? "Light radius" : "Sound radius"), "aria-valuemin": isLight ? 0.1 : 0.01, "aria-valuemax": isLight ? 200 : 1e6, "aria-valuenow": radius, [`data-${kind}-resize`]: original.id, "data-radius-resize": kind });
          const title = node("title", {});
          title.textContent = gwText("Drag to resize");
          handle.append(title);
          group.append(handle);
        }
        continue;
      }
      const o = resizePreview?.id === original.id ? { ...original, ...resizePreview, width: resizePreview.natural_width * resizePreview.scale, height: resizePreview.natural_height * resizePreview.scale } : original;
      const vertices = corners(o), points = vertices.map((p) => preview ? transformedPoint(p, preview.center, preview.dx, preview.dy, preview.angle) : p).map((p) => `${p.x},${p.y}`).join(" ");
      group.append(node("polygon", { points, fill: "#e1b46608", stroke: "#ffe29a", "stroke-width": 1.5 / v.scale, "stroke-dasharray": `${5 / v.scale} ${3 / v.scale}`, "data-selected-object": o.key }));
      if (o.kind === "image" && selected.length === 1 && stateAPI.getPath("_layer") !== "composition") vertices.forEach((p, i) => {
        group.append(node("rect", { x: p.x - 6 / v.scale, y: p.y - 6 / v.scale, width: 12 / v.scale, height: 12 / v.scale, fill: "#e9c46a", stroke: "#171d23", "stroke-width": 1 / v.scale, "pointer-events": "all", cursor: "nwse-resize", tabindex: 0, role: "button", "aria-label": gwText("Drag to resize"), "data-image-resize": i }));
      });
    }
    if (drag && !drag.moving) {
      const a = drag.from, b = drag.to;
      group.append(node("rect", { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), width: Math.abs(a.x - b.x), height: Math.abs(a.y - b.y), fill: "#e1b46618", stroke: "#e1b466", "stroke-width": 1 / v.scale }));
    }
  }
  function publish() {
    const value = preview ? { ...preview, objects: drag?.objects || chosen() } : void 0;
    board.previewSelection?.(value);
    window.dispatchEvent(new CustomEvent("gravewright:selection-preview", { detail: value }));
    paint();
  }
  function select(keys) {
    selected = keys;
    window.dispatchEvent(new CustomEvent("gravewright:mixed-selection", { detail: { ids: chosen().filter((o) => o.kind === "token").map((o) => o.id), mixed: mixed() } }));
    paint();
  }
  function cancel() {
    clearTimeout(timer);
    clearTimeout(pingTimer);
    cancelAnimationFrame(rangeFrame);
    rangeFrame = void 0;
    if (drag && surface.hasPointerCapture(drag.id)) surface.releasePointerCapture(drag.id);
    drag = void 0;
    preview = void 0;
    if (rangePreview) {
      if (rangePreview.kind === "light") void board.update({ state });
      rangePreview = void 0;
    }
    if (resizePreview) {
      resizePreview = void 0;
      void previewBoardImage(board, state);
    }
    menu?.remove();
    menu = void 0;
    publish();
  }
  const ignored = (e) => e.target.closest("button,input,textarea,select,dialog,.gw-window,.directory-context-menu,.game-dock,.door-controls,.smart-image-controls,.image-workspace,.card-placement");
  function down(e) {
    if (!active() || busy || e.button !== 0 || ignored(e)) return;
    if (gm && e.target.closest("[data-radius-resize]")) {
      const o2 = chosen()[0];
      if (!["light", "sound"].includes(o2?.kind) || selected.length !== 1) return;
      stop(e);
      cancel();
      const p2 = point(e);
      drag = { id: e.pointerId, from: p2, to: p2, moving: true, source: { ...o2.data, kind: o2.kind } };
      surface.setPointerCapture(e.pointerId);
      return;
    }
    const p = point(e), handle = e.target.closest("[data-image-resize]");
    if (handle) {
      const o2 = chosen()[0];
      if (o2?.kind !== "image") return;
      stop(e);
      cancel();
      drag = { id: e.pointerId, from: p, to: p, moving: true, image: { ...o2.data }, corner: [{ x: -1, y: -1 }, { x: 1, y: -1 }, { x: 1, y: 1 }, { x: -1, y: 1 }][Number(handle.dataset.imageResize)] };
      surface.setPointerCapture(e.pointerId);
      return;
    }
    const o = pick(p);
    if (e.ctrlKey && !mixed() || o?.kind === "token" && !mixed() && !e.shiftKey) return;
    stop(e);
    cancel();
    notice.hidden = true;
    if (o) select(e.shiftKey ? selected.includes(o.key) ? selected.filter((k) => k !== o.key) : [...selected, o.key] : selected.includes(o.key) ? selected : [o.key]);
    else if (!e.shiftKey) select([]);
    drag = { id: e.pointerId, from: p, to: p, objects: chosen(), additive: [...selected], moving: !!o };
    surface.setPointerCapture(e.pointerId);
    if (!o) pingTimer = setTimeout(() => {
      if (drag) window.gravewrightMaps?.ping(p, e.shiftKey);
    }, 700);
    paint();
  }
  function move(e) {
    if (!active()) return;
    lastPoint = point(e);
    if (!drag || drag.id !== e.pointerId) return;
    stop(e);
    drag.to = lastPoint;
    if (drag.source) {
      const source = drag.source, distance = Math.hypot(lastPoint.x - source.x, lastPoint.y - source.y);
      rangePreview = { ...source, ...source.kind === "light" ? resizeLight(source, distance / cell()) : { radius: soundRadius(distance / soundUnit()) } };
      if (!rangeFrame) rangeFrame = requestAnimationFrame(() => {
        rangeFrame = void 0;
        if (!signal.aborted && rangePreview) {
          if (rangePreview.kind === "light") void board.update({ state: { ...state, lights: state.lights.map((light) => light.id === rangePreview.id ? rangePreview : light) } });
          paint();
        }
      });
      return;
    }
    if (drag.image) {
      resizePreview = resizeImage(drag.image, drag.corner, drag.from, lastPoint);
      void previewBoardImage(board, state, resizePreview);
      paint();
      return;
    }
    if (Math.hypot(lastPoint.x - drag.from.x, lastPoint.y - drag.from.y) * board.viewport().scale > 10) clearTimeout(pingTimer);
    if (drag.moving) {
      preview = { center: centerOf(drag.objects), dx: lastPoint.x - drag.from.x, dy: lastPoint.y - drag.from.y, angle: 0 };
      publish();
    } else {
      const a = drag.from, b = lastPoint;
      select([.../* @__PURE__ */ new Set([...drag.additive, ...all().filter((o) => corners(o).every((p) => p.x >= Math.min(a.x, b.x) && p.x <= Math.max(a.x, b.x) && p.y >= Math.min(a.y, b.y) && p.y <= Math.max(a.y, b.y))).map((o) => o.key)])]);
    }
  }
  function up(e) {
    if (!drag || drag.id !== e.pointerId) return;
    const moved = Math.hypot(point(e).x - drag.from.x, point(e).y - drag.from.y) * board.viewport().scale > 3;
    if (drag.source && !moved) {
      stop(e);
      cancel();
      return;
    }
    move(e);
    stop(e);
    const t = preview, image = drag.image && resizePreview, original = drag.image, source = drag.source && rangePreview;
    clearTimeout(pingTimer);
    if (surface.hasPointerCapture(e.pointerId)) surface.releasePointerCapture(e.pointerId);
    drag = void 0;
    if (source) {
      void saveRadius(source);
      return;
    }
    if (image) {
      if (image.scale !== original.scale) void saveResize(image);
      else cancel();
      return;
    }
    if (t && Math.abs(t.dx) + Math.abs(t.dy) > 0.5) void execute("transform", t);
    else {
      preview = void 0;
      publish();
    }
  }
  async function saveRadius(source, focus = false) {
    busy = true;
    notice.hidden = true;
    cancelAnimationFrame(rangeFrame);
    rangeFrame = void 0;
    try {
      if (source.kind === "light") await api.command("lights", "update", { light_id: source.id, dim_radius: source.dim_radius, bright_radius: source.bright_radius });
      else await window.gravewrightTableMedia.areaCommand("spatial-sounds", "update", { rid: source.id, expected_version: source.version, patch: { radius: source.radius * soundUnit() } });
      await api.read();
    } catch (error) {
      if (!signal.aborted) {
        notice.textContent = error.message;
        notice.hidden = false;
        try {
          await api.read();
        } catch (refreshError) {
          notice.textContent += "\n" + refreshError.message;
        }
      }
    } finally {
      busy = false;
      rangePreview = void 0;
      if (!signal.aborted) {
        if (source.kind === "light") void board.update({ state });
        paint();
        if (focus) svg.querySelector("[data-radius-resize][role=slider]")?.focus();
      }
    }
  }
  async function saveResize(image) {
    busy = true;
    notice.hidden = true;
    try {
      await api.command("images", "update", { placement_id: image.id, x: image.x, y: image.y, scale: image.scale, expected_version: image.version });
      await api.read();
    } catch (error) {
      if (!signal.aborted) {
        notice.textContent = error.message;
        notice.hidden = false;
      }
    } finally {
      busy = false;
      resizePreview = void 0;
      if (!signal.aborted) {
        void previewBoardImage(board, state);
        paint();
      }
    }
  }
  const tokenCommand = (action, data) => window.gravewrightRealtime.resourceCommand("tokens", action, { ...data, mapId: map.id });
  const tokenApi = { remove: (_, id) => tokenCommand("remove", { tokenIds: [id] }), move: async (_, id, data) => {
    const result = await tokenCommand("move", { id, ...data });
    return result.tokens.find((t) => t.id === id);
  }, command: (_c, _m, action, data) => tokenCommand(action, data) };
  const adapter = { command: (_c, _b, area, action, data) => ["cards", "spatial-sounds"].includes(area) ? window.gravewrightTableMedia.areaCommand(area, action, data) : api.command(area, action, data) };
  async function execute(action, t = preview || { center: chosen().length ? centerOf(chosen()) : { x: 0, y: 0 }, dx: 0, dy: 0, angle: 0 }) {
    if (!active() || busy || !chosen().length) return;
    clearTimeout(timer);
    busy = true;
    menu?.remove();
    dialog?.close();
    notice.hidden = true;
    const rows = chosen();
    try {
      const result = await applySelection(adapter, tokenApi, map.containerId, map.blockId, map.id, cell(), state, rows, action, t.center, t.dx, t.dy, t.angle, origin());
      if (signal.aborted) return;
      if (["delete", "transform"].includes(action)) measurements.replace(transformMeasures(measurements.rows(), rows.filter((o) => o.kind === "measure").map((o) => o.id), action, t.center, t.dx, t.dy, t.angle));
      if (result.failed.length) {
        notice.textContent = `${result.failed.length} object(s) refused. Other changes were applied. Refreshing the scene\u2026`;
        notice.hidden = false;
        select(result.failed);
      } else if (action === "delete") select([]);
      await api.read();
    } catch (error) {
      if (!signal.aborted) {
        notice.textContent = error.message;
        notice.hidden = false;
      }
    } finally {
      busy = false;
      preview = void 0;
      if (!signal.aborted) publish();
    }
  }
  function rotate(angle, defer = false) {
    if (busy || drag || !chosen().length) return;
    preview = { ...preview || { center: rotationCenter(chosen()), dx: 0, dy: 0, angle: 0 }, angle: (preview?.angle || 0) + angle };
    publish();
    clearTimeout(timer);
    if (defer) timer = setTimeout(() => void execute("transform"), 180);
    else void execute("transform");
  }
  function copy() {
    clipboard = [...effects(state), ...effects(state, "lighting")].filter((o) => selected.includes(o.key));
    menu?.remove();
  }
  async function paste() {
    if (!active() || !clipboard.some(inWorkspace) || busy) return;
    busy = true;
    try {
      for (const area of ["effects", "light-selection"]) {
        const rows = translatedCopies(clipboard.filter(inWorkspace), lastPoint).filter((o) => o.kind === "light" === (area === "light-selection"));
        if (rows.length) await api.command(area, "paste", { effects: rows });
      }
      await api.read();
    } catch (error) {
      notice.textContent = error.message;
      notice.hidden = false;
    } finally {
      busy = false;
    }
  }
  function confirmDelete() {
    dialog?.close();
    dialog = openFormModal(modalText("Remove scene objects", "Remover objetos da cena"), [], () => execute("delete"), { key: "scene-selection-delete", submitLabel: modalText("Remove selection", "Remover sele\xE7\xE3o") });
    const text = document.createElement("p");
    text.textContent = modalText(`Remove ${chosen().length} selected object(s)?`, `Remover ${chosen().length} objeto(s) selecionado(s)?`);
    dialog.querySelector("[data-fields]").append(text);
  }
  function context(e) {
    if (!active() || ignored(e)) return;
    const o = pick(point(e));
    if (!o || o.kind === "token" && !mixed()) return;
    stop(e);
    cancel();
    lastPoint = point(e);
    if (!selected.includes(o.key)) select([o.key]);
    menu = document.createElement("menu");
    menu.className = "directory-context-menu gw-folder-menu";
    menu.style.position = "fixed";
    menu.style.left = `${e.clientX}px`;
    menu.style.top = `${e.clientY}px`;
    function add(label, fn) {
      const b = document.createElement("button");
      b.textContent = label;
      b.onclick = () => {
        menu?.remove();
        fn();
      };
      menu.append(b);
    }
    if (chosen().some((o2) => ["light", "particle", "shader"].includes(o2.kind))) add("Copy lights and effects", copy);
    if (clipboard.length) add("Paste lights and effects", () => void paste());
    if (chosen().length === 1 && (!["image", "card", "zone"].includes(o.kind) || o.kind === "zone" && o.data.region)) add(gwText("Edit"), () => editObject(o, e));
    add("Rotate selection \u221290\xB0", () => rotate(-90));
    add("Rotate selection +90\xB0", () => rotate(90));
    if (chosen().some((o2) => o2.kind === "image" && !isGMImage(o2.data))) add(modalText("Move to GM image layer", "Mover para camada de imagens do GM"), () => void execute("hide"));
    if (chosen().some((o2) => o2.kind === "image" && isGMImage(o2.data) && canMoveImageToGame(o2.data))) add(modalText("Move to image layer", "Mover para camada de imagens"), () => void execute("show"));
    if (chosen().some((o2) => o2.kind === "card")) add("Flip selected cards", () => void execute("flip"));
    add("Delete selection", confirmDelete);
    document.body.append(menu);
  }
  function editObject(object, event) {
    window.dispatchEvent(new CustomEvent("gravewright:selection-edit", { detail: { object, event } }));
  }
  function double(e) {
    if (!active() || ignored(e)) return;
    const o = pick(point(e));
    if (!o || o.kind === "token") return;
    stop(e);
    editObject(o, e);
  }
  function key(e) {
    if (!active() || e.target.closest?.("input,textarea,select,[contenteditable=true],[role=dialog],[role=alertdialog]") || document.querySelector(".ownership-modal-overlay:not([hidden])")) return;
    if (gm && e.target.hasAttribute?.("data-radius-resize") && ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)) {
      const object = chosen()[0], source = object?.data;
      if (!source || busy) return;
      stop(e);
      const step = (e.shiftKey ? 1 : 0.1) * (["ArrowUp", "ArrowRight"].includes(e.key) ? 1 : -1);
      void saveRadius({ ...source, kind: object.kind, ...object.kind === "light" ? resizeLight(source, source.dim_radius + step) : { radius: soundRadius(source.radius + step) } }, true);
      return;
    }
    if (e.target.closest?.(".image-workspace")) return;
    if (e.target.hasAttribute?.("data-image-resize") && ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)) {
      const image = chosen()[0]?.data;
      if (!image || busy) return;
      stop(e);
      const corner = [{ x: -1, y: -1 }, { x: 1, y: -1 }, { x: 1, y: 1 }, { x: -1, y: 1 }][Number(e.target.dataset.imageResize)], factor = ["ArrowUp", "ArrowRight"].includes(e.key) ? 1.1 : 1 / 1.1, angle = image.rotation * Math.PI / 180, dx = corner.x * image.natural_width * image.scale * (factor - 1), dy = corner.y * image.natural_height * image.scale * (factor - 1);
      void saveResize(resizeImage(image, corner, { x: 0, y: 0 }, { x: dx * Math.cos(angle) - dy * Math.sin(angle), y: dx * Math.sin(angle) + dy * Math.cos(angle) }));
      return;
    }
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "a") {
      stop(e);
      select(all().map((o) => o.key));
    } else if (k === "escape" && (mixed() || drag || preview)) {
      stop(e);
      cancel();
      select([]);
    } else if ((e.ctrlKey || e.metaKey) && ["c", "v"].includes(k) && (clipboard.length || chosen().some((o) => ["light", "particle", "shader"].includes(o.kind)))) {
      stop(e);
      if (k === "c") copy();
      else void paste();
    } else if (k === "f" && chosen().length && chosen().every((o) => o.kind === "card")) {
      stop(e);
      void execute("flip");
    } else if (["delete", "backspace"].includes(k) && mixed()) {
      stop(e);
      confirmDelete();
    }
  }
  for (const [event, handler] of [["pointerdown", down], ["pointermove", move], ["pointerup", up], ["pointercancel", cancel], ["contextmenu", context], ["dblclick", double]]) surface.addEventListener(event, handler, { capture: true, signal });
  surface.addEventListener("wheel", (e) => {
    if (active() && e.shiftKey && chosen().length) {
      stop(e);
      rotate(e.deltaY > 0 ? 15 : -15, true);
    }
  }, { capture: true, passive: false, signal });
  window.addEventListener("keydown", key, { capture: true, signal });
  window.addEventListener("blur", cancel, { signal });
  window.addEventListener("gravewright:token-selection", () => {
    if (!mixed()) select((window.gravewrightTokenSelection || []).map((id) => "token:" + id));
  }, { signal });
  window.addEventListener("gravewright:map-viewport", paint, { signal });
  window.addEventListener("gravewright:resources", ({ detail }) => {
    if (detail.module === "audio" && detail.sceneId === map.id) {
      state = { ...state, spatialSounds: detail.state.spatialSounds || [] };
      paint();
    }
  }, { signal });
  return { update(next) {
    if (selectionScope !== scope()) {
      cancel();
      selected = [];
      selectionScope = scope();
    }
    state = next;
    const valid = new Set(all().map((o) => o.key));
    selected = selected.filter((k) => valid.has(k));
    if (!active()) {
      cancel();
      selected = [];
    }
    paint();
  }, destroy() {
    abort.abort();
    cancel();
    dialog?.close();
    svg.remove();
    notice.remove();
  } };
}
export {
  createSelection
};
