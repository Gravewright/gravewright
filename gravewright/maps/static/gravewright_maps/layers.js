import { createTools } from "./tools.js";
import { journalPins } from './journal-pins.js';
import { stockPins } from '/static/gravewright_trade/map-pins.js';
import { exploredNames } from './hexcrawl/labels.js';
import { hexWorkspace } from './hexcrawl/workspace.js';
import { travelWorkspace } from './hexcrawl/travel.js';
import { lightingWorkspace } from "./lighting.js";
import { wallController } from "./walls/ui/walls.js";
import { wallPresets, wallPreset } from "./walls/model/walls.js";
import { createWallEditor } from './wall-editor.js';
import { canInteractWithBlueprintDoor } from './builder/blueprint-model.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { createDoorSoundTracker, playTableSound } from '/static/gravewright_table/sound-effects.js';
import { createDoorFeedback } from './door-feedback.js';
import { createDoorVisibility } from './door-visibility.js';
import {
  getPath,
  mergePatch,
} from "/static/gravewright_web/vendor/datastar-1.0.3.js";
const DOOR_APPEARANCES = {
  open: { label: 'Opened', color: '#80b99a', path: 'M-7 8V-7H2 M2 8V-8L-4 -9V7L2 8Z M-10 8H10 M6 8V-6H3 M-1 -1V1' },
  closed: { label: 'Closed', color: '#dfb96f', path: 'M-6 8V-8H6V8 M-10 8H10 M2 -1H2.5' },
  locked: { label: 'Locked', color: '#e58d83', path: 'M-6 -2H6Q8 -2 8 0V7Q8 9 6 9H-6Q-8 9 -8 7V0Q-8 -2 -6 -2Z M-4 -2V-5A4 4 0 0 1 4 -5V-2 M0 2V5' },
};
export const node = (tag, attrs = {}, text) => {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs))
    if (v !== undefined) el.setAttribute(k, v);
  if (text !== undefined) el.textContent = text;
  return el;
};
export const clone = (id) =>
  document
    .getElementById("map-" + id)
    .content.firstElementChild.cloneNode(true);
export const icon = (name) =>
  document
    .getElementById("map-layer-icons")
    .content.querySelector(`[data-icon="${name}"]`)
    .firstElementChild.cloneNode(true);
// Keep SVG hit targets stable while pointer gestures and double-clicks are in flight.
export function patchSVG(root, next) {
  const fresh = [...next.childNodes];
  for (let i = 0; i < fresh.length; i++) {
    const value = fresh[i],
      old = root.childNodes[i];
    if (!old) {
      root.append(value);
      continue;
    }
    if (old.nodeName !== value.nodeName) {
      old.replaceWith(value);
      continue;
    }
    if (value.nodeType === Node.TEXT_NODE) {
      if (old.textContent !== value.textContent)
        old.textContent = value.textContent;
      continue;
    }
    for (const a of [...old.attributes])
      if (!value.hasAttribute(a.name)) old.removeAttribute(a.name);
    for (const a of value.attributes)
      if (old.getAttribute(a.name) !== a.value)
        old.setAttribute(a.name, a.value);
    for (const event of [
      "onclick",
      "onkeydown",
      "onpointerdown",
      "oncontextmenu",
    ])
      old[event] = value[event];
    patchSVG(old, value);
  }
  while (root.childNodes.length > fresh.length) root.lastChild.remove();
}
export function createLayers(surface, board, map, gm, initial) {
  const translator = createTranslator();
  const doorVisible = createDoorVisibility();
  let tokenVision;
  const visionChanged = ({ detail }) => {
    if (detail.sceneId !== map.id) return;
    tokenVision = detail.vision;
    paint();
  };
  window.addEventListener('gravewright:token-vision', visionChanged);
  const doorSounds = createDoorSoundTracker(initial.walls);
  const resetDoorSounds = () => doorSounds.reset();
  window.addEventListener('gravewright:connected', resetDoorSounds);
  let state = initial,
    controller,
    closed = false,
    picker,
    editor,
    menu,
    confirm,
    painting = false,
    lighting, extra, pins, stocks, hexes, travel;
  const walls = node("svg", { class: "wall-workspace" }),
    doors = node("svg", { class: "door-controls" });
  surface.append(doors, walls);
  const doorFeedback = createDoorFeedback(surface, doors, message => translator.t(message));
  function lockedDoor(id) {
    playTableSound('door-locked');
    doorFeedback.locked(id);
  }
  const command = (area, action, data) =>
    window.gravewrightRealtime.mapCommand("objects", {
      mapId: map.id,
      area,
      action,
      data,
    });
  const read = async () => {
    const r = await fetch(`/api/maps/${map.id}/state`, { cache: "no-store" });
    if (!r.ok) throw Error("Could not load scene.");
    const next = await r.json();
    update(next);
    return next;
  };
  function update(next) {
    if (closed || next.sceneId !== map.id || next.version < state.version)
      return;
    for (const sound of doorSounds.update(next.walls)) playTableSound(sound);
    state = next;
    if (!lighting) void board.update({ state });
    controller?.update({ state });
    lighting?.update(state);
    extra?.update(state);
    pins?.update(state);
    stocks?.update(state);
    hexes?.update(state.exploration, state.travel);
    travel?.update(state.travel, state.exploration);
    paint();
  }
  function closeDialog(name) {
    if (name === "picker") {
      picker?.remove();
      picker = undefined;
    }
    if (name === "editor") {
      editor?.dispose();
      editor?.remove();
      editor = undefined;
    }
    if (name === "menu") {
      menu?.remove();
      menu = undefined;
    }
    if (name === "confirm") {
      confirm?.remove();
      confirm = undefined;
    }
  }
  function openPicker(view) {
    if (!picker) {
      picker = clone("wall-picker");
      document.body.append(picker);
      picker.querySelector("header button").onclick = () =>
        controller.call("closePicker");
      picker.onkeydown = (e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          controller.call("closePicker");
        }
      };
      const r = document
        .querySelector('[data-wall-tool="wall"]')
        ?.getBoundingClientRect();
      picker.style.left =
        Math.max(8, Math.min(innerWidth - 438, r?.left || 13)) + "px";
      picker.style.bottom = (r ? innerHeight - r.top + 8 : 89) + "px";
      const choices = picker.querySelector(".wall-picker__options");
      for (const [i, p] of wallPresets.entries()) {
        const b = document.createElement("button");
        b.dataset.preset = p.id;
        b.append(
          icon(
            [
              "LineSegment",
              "EyeSlash",
              "Steps",
              "Square",
              "GridFour",
              "Prohibit",
            ][i],
          ),
        );
        b.firstChild.style.color = p.color;
        const span = document.createElement("span");
        span.textContent = p.name;
        b.append(span);
        b.onmouseenter = b.onfocus = () => preview(p);
        b.onclick = () => controller.call("choose", p.id);
        choices.append(b);
      }
      choices.onmouseleave = () =>
        preview(wallPresets.find((p) => p.id === controller.view.choice));
    }
    for (const b of picker.querySelectorAll("[data-preset]"))
      b.setAttribute("aria-pressed", String(b.dataset.preset === view.choice));
    preview(view.preset);
  }
  function preview(p) {
    if (!picker) return;
    const el = picker.querySelector(".wall-picker__preview");
    el.style.setProperty("--wall-color", p.color);
    el.classList.toggle(
      "wall-picker__preview--pass",
      p.behavior.movement === "pass",
    );
    el.classList.toggle(
      "wall-picker__preview--animated",
      document.documentElement.dataset.renderProfile !== "performance",
    );
    el.setAttribute("role", "img");
    el.setAttribute("aria-label", `Preview: ${p.name}. ${p.description}`);
    el.querySelector("span").textContent = p.description;
    const line = el.querySelector("[data-wall-line]");
    line.setAttribute(
      "d",
      p.id === "elevation" ? "M195 102V75H208V48H221V21" : "M215 16V107",
    );
    line.setAttribute("stroke", p.color);
    line.setAttribute(
      "stroke-dasharray",
      ["secret", "invisible"].includes(p.id) ? "8 5" : "none",
    );
    el.querySelector("[data-wall-bars]").setAttribute("stroke", p.color);
    el.querySelector("[data-wall-bars]").style.display = [
      "bars",
      "window",
    ].includes(p.id)
      ? ""
      : "none";
    el.querySelector("[data-wall-beam]").setAttribute(
      "opacity",
      p.behavior.light === "pass" ? 0.15 : 0.03,
    );
  }
  function openEditor(view) {
    if (editor?.dataset.id !== view.editing.id) {
      closeDialog("editor");
      const w = view.editing;
      editor = createWallEditor(w, {
        onClose: () => controller.call('closeEditor'),
        onSave: patch => controller.call('run', 'walls', 'update',
          { wall_id: w.id, version: w.version, ...patch }, () => controller.call('closeEditor')),
      });
      document.body.append(editor);
    }
    editor.setState({ busy: view.busy, error: view.error });
  }
  function context(view) {
    if (menu?.dataset.id === view.context.wall.id) return;
    closeDialog("menu");
    menu = document.createElement("menu");
    menu.className = "gw-folder-menu directory-context-menu";
    menu.setAttribute("role", "menu");
    menu.setAttribute("aria-label", translator.t("Wall actions"));
    menu.dataset.id = view.context.wall.id;
    menu.style.zIndex = 1500;
    menu.style.left =
      Math.max(8, Math.min(innerWidth - 210, view.context.x)) + "px";
    menu.style.top =
      Math.max(8, Math.min(innerHeight - 270, view.context.y)) + "px";
    const c = view.context,
      w = c.wall,
      items = [
        ["PencilSimple", "Configure", () => controller.call("edit", w)],
        ...(w.kind === "door"
          ? [
              [
                "Door",
                w.door_state === "open" ? "Close" : "Open",
                () => controller.call("setDoorState", w, w.door_state === "open" ? "closed" : "open"),
              ],
              [
                "Lock",
                w.door_state === "locked" ? "Unlock" : "Lock",
                () => controller.call("setDoorState", w, w.door_state === "locked" ? "closed" : "locked"),
              ],
            ]
          : [
              [
                "Scissors",
                "Split here",
                () => controller.call("split", w, c.world),
              ],
            ]),
        ["Copy", "Copy selection", () => controller.call("copy")],
        ["Clipboard", "Paste", () => controller.call("paste", c.world)],
        ["Trash", "Remove selection", () => controller.call("remove")],
      ];
    for (const [name, label, action] of items) {
      const li = document.createElement("li"),
        b = document.createElement("button");
      b.append(icon(name), document.createTextNode(translator.t(label)));
      if (name === "Trash") b.className = "is-danger";
      if (name === "Clipboard") b.disabled = !view.clipboard.length;
      b.onclick = action;
      li.append(b);
      menu.append(li);
    }
    document.body.append(menu);
  }
  function paint() {
    if (closed || painting || !controller) return;
    painting = true;
    try {
      const v = board.viewport(),
        view = controller.view,
        active = gm && getPath("_layer") === "walls";
      walls.hidden = !active;
      walls.style.display = active ? "" : "none";
      walls.style.pointerEvents = '';
      walls.classList.toggle(
        "wall-workspace--measure",
        getPath("_tool") === "measure",
      );
      const wallTree = document.createDocumentFragment(),
        doorTree = document.createDocumentFragment();
      if (active) {
        const g = node("g", {
          transform: `translate(${v.x} ${v.y}) scale(${v.scale})`,
        });
        for (const w of view.rendered) {
          const color =
            w.kind === "door"
              ? w.door_state === "open"
                ? "#79c3a3"
                : w.door_state === "locked"
                  ? "#ef9393"
                  : "#dfba75"
              : wallPreset(w).color;
          const group = node("g", {
            "data-wall-id": w.id,
            "data-wall-selected": String(view.selected.includes(w.id)),
            style: `color:${color}`,
            "aria-label": w.kind === "door" ? "Door" : wallPreset(w).name,
            role: "button",
            tabindex: 0,
          });
          group.onkeydown = (e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              controller.call("edit", w);
            }
          };
          const a = { x1: w.x1, y1: w.y1, x2: w.x2, y2: w.y2 };
          group.append(
            node("line", {
              ...a,
              stroke: "transparent",
              "stroke-width": 16 / v.scale,
            }),
            node("line", {
              ...a,
              stroke: "currentColor",
              "stroke-width": (view.selected.includes(w.id) ? 5 : 3) / v.scale,
              "stroke-dasharray":
                w.door_state === "open" ||
                ["secret", "invisible"].includes(w.presentation)
                  ? `${8 / v.scale} ${5 / v.scale}`
                  : undefined,
            }),
          );
          for (const n of [1, 2])
            group.append(
              node("circle", {
                "data-wall-node": w.id,
                "data-endpoint": n,
                cursor: view.busy ? "wait" : "grab",
                cx: w["x" + n],
                cy: w["y" + n],
                r: 4 / v.scale,
                fill: "var(--surface)",
                stroke: "currentColor",
                "stroke-width": 1 / v.scale,
              }),
            );
          if (w.kind === "door" || w.vertical_top != null)
            group.append(
              node(
                "text",
                {
                  x: (w.x1 + w.x2) / 2,
                  y: (w.y1 + w.y2) / 2 - 8 / v.scale,
                  "font-size": 11 / v.scale,
                  "text-anchor": "middle",
                  fill: "currentColor",
                },
                w.kind === "door"
                  ? w.door_state === "open"
                    ? "Open"
                    : w.door_state === "locked"
                      ? "Locked"
                      : "Door"
                  : `${w.vertical_bottom} – ${w.vertical_top}`,
              ),
            );
          g.append(group);
        }
        if (view.start)
          g.append(
            node("line", {
              x1: view.start.x,
              y1: view.start.y,
              x2: view.cursor.x,
              y2: view.cursor.y,
              stroke: view.preset.color,
              "stroke-width": 2 / v.scale,
              "stroke-dasharray": `${5 / v.scale} ${3 / v.scale}`,
            }),
          );
        if (view.marquee) {
          const { from, to } = view.marquee;
          g.append(
            node("rect", {
              x: Math.min(from.x, to.x),
              y: Math.min(from.y, to.y),
              width: Math.abs(to.x - from.x),
              height: Math.abs(to.y - from.y),
              fill: "#d6b57822",
              stroke: "#d6b578",
              "stroke-width": 1 / v.scale,
            }),
          );
        }
        wallTree.append(g);

      }
      for (const w of state.walls.filter((w) => w.kind === "door")) {
        if (!doorVisible(w, state, tokenVision ?? state.vision, map.gridSize * map.imageScale, gm,
          map.width * map.imageScale, map.height * map.imageScale)) continue;
        const appearance = DOOR_APPEARANCES[w.door_state] || DOOR_APPEARANCES.closed;
        const label = `${translator.t('Door')}: ${translator.t(appearance.label)}`;
        const g = node("g", {
          transform: `translate(${v.x + ((w.x1 + w.x2) / 2) * v.scale} ${v.y + ((w.y1 + w.y2) / 2) * v.scale})`,
          role: "button",
          tabindex: 0,
          "aria-label": label,
          "data-door-id": w.id,
          "data-door-state": w.door_state,
          "aria-disabled": String(
            view.busy || !canInteractWithBlueprintDoor(w, gm),
          ),
        });
        g.append(
          node("rect", {
            x: -13,
            y: -13,
            width: 26,
            height: 26,
            rx: 5,
            fill: "#10151be6",
          }),
          node("path", {
            d: appearance.path,
            'data-door-glyph': '',
            fill: "none",
            stroke: appearance.color,
            "stroke-width": 1.6,
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
          }),
          node(
            "title",
            {},
            label,
          ),
        );
        g.onpointerdown = (e) => e.stopPropagation();
        const operate = (e, lock = false) => {
          e.preventDefault();
          e.stopPropagation();
          if (view.busy || !gm && lock) return;
          if (!canInteractWithBlueprintDoor(w, gm)) {
            if (w.door_state === 'locked' && w.interactionEnabled !== false) lockedDoor(w.id);
            return;
          }
          controller.call("operate", w, lock);
        };
        g.onclick = operate;
        g.oncontextmenu = (e) => operate(e, true);
        g.onkeydown = (e) => {
          if (e.key === "Enter") operate(e);
        };
        doorTree.append(g);
      }
      patchSVG(walls, wallTree);
      patchSVG(doors, doorTree);
      if (active && view.picker) openPicker(view);
      else closeDialog("picker");
      if (active && view.editing) openEditor(view);
      else closeDialog("editor");
      if (active && view.context) context(view);
      else closeDialog("menu");
      if (active && view.clearConfirm && !confirm) {
        confirm = clone("layer-confirm");
        confirm.setAttribute("aria-label", "Clear walls");
        confirm.querySelector("strong").textContent =
          "Clear all walls and doors in this scene?";
        const b = confirm.querySelectorAll("button");
        b[0].onclick = () => controller.call("closeClear");
        b[1].onclick = () =>
          controller.call("run", "wall-selection", "clear", {}, () =>
            controller.call("closeClear"),
          );
        document.body.append(confirm);
      }
      if (!active || !view.clearConfirm) closeDialog("confirm");
      if (confirm) confirm.querySelectorAll("button")[1].disabled = view.busy;
    } finally {
      painting = false;
    }
  }
  const gridProps = () => ({
    cell: map.gridSize * map.imageScale,
    grid: map.gridVisible,
    gridType: map.gridType,
    origin: { x: (map.gridOffsetX || 0) * map.imageScale, y: (map.gridOffsetY || 0) * map.imageScale },
  });
  controller = wallController(walls, {
    props: {
      gm,
      state,
      viewport: board.viewport(),
      tool: "managed",
      containerId: map.containerId,
      blockId: map.blockId,
      ...gridProps(),
    },
    command,
    read,
    repaint: paint,
    emit(type, next) {
      if (type === 'door-locked') lockedDoor(next);
      if (type === 'door-error') doorFeedback.error(next);
      if (type === 'door-operated') doorFeedback.clear();
      if (type === "changed") update(next);
      if (type === "tool") {
        mergePatch({ _tool: next });
        sync();
      }
    },
  });
  function sync() {
    controller.update({
      viewport: board.viewport(),
      tool: gm && getPath("_layer") === "walls" ? getPath("_tool") : "managed",
    });
    paint();
  }
  function click(e) {
    const button = e.target.closest("[data-wall-tool]");
    if (button && gm && getPath("_layer") === "walls")
      controller.call("action", button.dataset.wallTool);
    sync();
  }
  function outside(e) {
    if (!e.target.closest(".directory-context-menu") && controller.view.context)
      controller.call("closeMenu");
  }
  function editSelection({detail:{object}}){
    if(object.kind==='wall'){mergePatch({_layer:'walls',_tool:'select'});sync();controller.call('edit',object.data);}
    if(object.kind==='light')lighting?.edit(object.data);
  }
  window.addEventListener('gravewright:selection-edit',editSelection);
  window.addEventListener("click", click);
  window.addEventListener("pointerdown", outside);
  window.addEventListener("gravewright:map-viewport", sync);
  sync();
  lighting = lightingWorkspace(surface, board, map, gm, {
    command,
    read,
    get state() {
      return state;
    },
  });
  pins = journalPins(surface, board, map, gm, {command, read});
  pins.update(state);
  stocks = stockPins(surface, board, map, gm, {command, read});
  stocks.update(state);
  hexes = gm ? hexWorkspace(surface, board, map) : exploredNames(surface, board, map);
  hexes.update(state.exploration, state.travel);
  travel = travelWorkspace(surface, board, map, gm);
  travel.update(state.travel, state.exploration);
  extra = createTools(surface,board,map,gm,{command,read,get state(){return state;}},{getPath,mergePatch});
  return {
    update,
    command,
    read,
    setMap(next) {
      Object.assign(map, next);
      extra?.setMap(next);
      stocks?.setMap();
      hexes?.setMap();
      travel?.setMap();
      controller.update({
        ...gridProps(),
      });
    },
    get state() {
      return state;
    },
    destroy() {
      closed = true;
      window.removeEventListener('gravewright:connected', resetDoorSounds);
      window.removeEventListener('gravewright:token-vision', visionChanged);
      doorFeedback.destroy();
      window.removeEventListener('gravewright:selection-edit',editSelection);
      extra?.destroy();
      pins?.destroy();
      stocks?.destroy();
      hexes?.destroy();
      travel?.destroy();
      lighting?.destroy();
      controller.destroy();
      for (const name of ["picker", "editor", "menu", "confirm"])
        closeDialog(name);
      walls.remove();
      doors.remove();
      window.removeEventListener("click", click);
      window.removeEventListener("pointerdown", outside);
      window.removeEventListener("gravewright:map-viewport", sync);
    },
  };
}
