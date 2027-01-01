import { openPermissions } from '/static/gravewright_table/permissions.js';
import { detachWindow, restoreWindow } from '/static/gravewright_table/window-controls.js';
import { mountModal } from '/static/gravewright_table/modal.js';
import { confirmRemoval, mountFormTabs, modalText, openFormModal } from '/static/gravewright_table/form-modal.js';
import '/static/gravewright_table/realtime.js';
import { initialContent, sceneRestored, afterContentReady } from '/static/gravewright_table/content-state.js';
import { directoryView } from "./directory.js";
import { canContain, layerPath, layersBelow, MAX_LAYERS } from "./map-layers.js";
import { openUniversalVtt } from './universal-vtt.js';
import { createFloorActions } from './scene-floors.js';
import { createSceneBuilder } from './scene-builder.js';
import { HttpClient } from '/static/gravewright_modules/http-client.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { mountMapPointers } from './map-pointer.js';
import {
  mergePatch,
  getPath,
} from "/static/gravewright_web/vendor/datastar-1.0.3.js";
const panel = document.getElementById("maps-panel");
const workspace = document.getElementById("table-workspace");
const campaign = workspace.dataset.tableId;
const builderLifetime = new AbortController();
const builderHttp = new HttpClient(undefined, () => builderLifetime.signal);
const editWithBuilder = createSceneBuilder({ campaignId: campaign, signal: builderLifetime.signal,
  post: (...args) => builderHttp.post(...args), navigate: projectId => {
    const url = new URL(`/game/${campaign}/map-builder`, window.location.origin);
    url.searchParams.set('project', projectId); window.location.assign(url.href);
  },
});
const interchangeTranslator = createTranslator();
const interchangeText = (key, values) => interchangeTranslator.t(key, values);
const labels = JSON.parse(
  document.getElementById("map-text")?.textContent || "{}",
);
const clone = (name) =>
  document
    .getElementById("map-" + name)
    .content.firstElementChild.cloneNode(true);
const show = (element, on) => element.toggleAttribute("hidden", !on);
const defaults = {
  name: "",
  gridType: "square",
  gridSize: 70,
  gridOffsetX: 0,
  gridOffsetY: 0,
  imageScale: 1,
  measureValue: 1,
  measureUnit: "",
  visibility: "players",
  gridVisible: true,
  gridColor: "#79d9c0",
  gridOpacity: 0.4,
  activate: true,
};
let state = { maps: [], folders: [], activeMapId: null, is_gm: false },
  current,
  following = true,
  board,
  boardNode,
  generation = 0,
  dialog,
  menu,
  popup,
  calibration,
  layers,
  tokens,
  boardMapId, boardLevelId;
const floorActions = createFloorActions({ signal: builderLifetime.signal, t: interchangeText,
  maps: () => state.maps, current: () => current, players: () => state.players || [],
  command: (...args) => command(...args), navigate: map => navigate(map),
  createMap: (parent, floor) => createLayer(parent.id, { floor }), refresh: async () => {
    receiveState(await builderHttp.get(`/api/containers/${campaign}/scenes`));
  },
});
mountMapPointers(workspace, {
  getScene: () => ({ map: current, board }),
  send: payload => window.gravewrightRealtime?.mapCursor(payload) || false,
});
const sceneText = {
  activateSelected: interchangeText('Activate for selected players'),
  preview: interchangeText('View scene'),
  activate: interchangeText('Activate for players'),
  preload: interchangeText('Preload scene'),
  loading: interchangeText('Preloading'),
  ready: interchangeText('Preloaded'),
  editBuilder: interchangeText('Edit Scene'),
  exportUniversal: interchangeText('Export Universal VTT'),
  addLayer: interchangeText('Create map inside'),
  moveLayer: interchangeText('Move into another map'),
  detachLayer: interchangeText('Separate from the larger map'),
};
let preloadTask, preloadAbort, preloadGeneration = 0, preparing, prepared, preparedTimer;
function cancelPreparation() {
  ++preloadGeneration;
  preloadAbort?.abort(); preloadTask?.cancel();
  preloadAbort = preloadTask = undefined; preparing = undefined;
}
async function prepare(map) {
  cancelPreparation();
  const revision = preloadGeneration;
  clearTimeout(preparedTimer);
  preparing = map.id; prepared = undefined; tree();
  await new Promise(resolve => afterContentReady(resolve));
  if (revision !== preloadGeneration) return;
  const abort = preloadAbort = new AbortController();
  try {
    const [{ preloadScene }, response] = await Promise.all([
      import('./vendor/board.js'),
      fetch(`/api/maps/${map.id}/manifest`, {signal: abort.signal, cache: 'no-store', priority: 'low'}),
    ]);
    if (!response.ok) throw Error(labels.mapFailed);
    const manifest = await response.json();
    if (revision !== preloadGeneration) return;
    const surface = document.querySelector('.game-table__scene-frame');
    preloadTask = preloadScene(manifest, {width: surface.clientWidth, height: surface.clientHeight}, map.initialView);
    await preloadTask.done;
    if (revision === preloadGeneration) {
      prepared = {id: map.id, version: map.version};
      preparedTimer = setTimeout(() => { prepared = undefined; tree(); }, 60_000);
    }
  } catch (cause) { if (revision === preloadGeneration && cause.name !== 'AbortError') error(cause.message); }
  finally { if (revision === preloadGeneration) { preparing = undefined; tree(); } }
}
const layersKey = `gravewright.layers.${campaign}`;
/** Whether the layers of a map are listed: the last choice, or the way to the current map. */
const expandedLayers = (map) => {
  try {
    const saved = localStorage.getItem(layersKey + "." + map.id);
    if (saved) return saved === "true";
  } catch { /* Without storage only the current map opens its way. */ }
  return Boolean(current) && layerPath(state.maps, current.id).slice(0, -1).some((row) => row.id === map.id);
};
const closedKey = `gravewright.directory.${campaign}.scenes`;
const expandedFolder = (id) => {
  try {
    return localStorage.getItem(closedKey + "." + id) === "true";
  } catch {
    return false;
  }
};
const command = (action, data) =>
  window.gravewrightRealtime.mapCommand(action, data);
function error(message) {
  const el = panel.querySelector("[role=alert]");
  el.textContent = message;
  show(el, true);
}
function options(select) {
  select.replaceChildren();
  const empty = new Option(labels.noGroup || "No group", "");
  select.append(empty);
  for (const folder of state.folders)
    select.append(new Option(folder.label, folder.id));
}
function form(kind, onSubmit) {
  if (dialog?.close) dialog.close(); else dialog?.remove();
  const el = clone(kind);
  el.classList.add('table-modal-window');
  el.dataset.windowKey = 'scene-form:' + kind;
  dialog = el;
  let saving = false;
  el.querySelector("header button").onclick = () => { if (!saving) el.close(); };
  const cancel = el.querySelector('[data-cancel]');
  if (cancel) { cancel.textContent = modalText('Cancel'); cancel.onclick = () => { if (!saving) el.close(); }; }
  el.onsubmit = async (e) => {
    e.preventDefault();
    if (saving) return;
    saving = true;
    const button = el.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await onSubmit(el);
      el.close();
    } catch (cause) {
      const error = el.querySelector("[role=alert]");
      error.textContent = interchangeText(cause.message);
      show(error, true);
    } finally {
      button.disabled = false;
      saving = false;
    }
  };
  mountFormTabs(el);
  mountModal(el, {canClose: () => !saving});
  return el;
}
function populate(el, data) {
  for (const field of el.querySelectorAll("[name]")) {
    if (field.type === "file") continue;
    if (field.name === "groupId") options(field);
    if (field.type === "checkbox") field.checked = !!data[field.name];
    else field.value = data[field.name] ?? "";
  }
  // A map that only the GM sees cannot be opened by players; the choice is kept.
  const open = el.querySelector("[name=playerNavigation]"), visibility = el.querySelector("[name=visibility]");
  if (open) (visibility.onchange = () => { open.disabled = visibility.value === "gm"; })();
  const range = el.querySelector("[name=gridOpacity]");
  if (range) {
    const output = range.parentElement.querySelector("output");
    output.value = Number(range.value).toFixed(1);
    range.oninput = () => (output.value = Number(range.value).toFixed(1));
  }
}
function values(el) {
  const data = {};
  for (const input of el.querySelectorAll("[name]")) {
    if (input.type === "file") continue;
    data[input.name] =
      input.type === "checkbox"
        ? input.checked
        : ["number", "range"].includes(input.type) ||
            ["gridOffsetX", "gridOffsetY"].includes(input.name)
          ? Number(input.value)
          : input.value;
  }
  return data;
}
function csrf() {
  return (
    document.cookie
      .split("; ")
      .find((c) => c.startsWith("gravewright-csrf="))
      ?.split("=")
      .slice(1)
      .join("=") || ""
  );
}
/**
 * Create a map inside another one. `opener` names the region or point that will open
 * it; without one it only becomes a layer.
 */
function createLayer(parentId, { name, opener, floor } = {}) {
  const parent = state.maps.find(map => map.id === parentId);
  if (!parent) return;
  if (!opener && layerPath(state.maps, parentId).length >= MAX_LAYERS) { error(interchangeText('Maps support at most {count} layers.', { count: MAX_LAYERS })); return; }
  createScene(parent.groupId || "", { parent, opener, name: name || "", floor,
    ...(floor ? { target: { parentId, floor, expectedParentVersion: parent.version } } : {}),
    attach: mapId => opener ? command('hexes', { op: 'link', mapId: parentId, ...opener, sceneId: mapId }) : command('layer', { mapId, parentId }) });
}
/** Show a map that was just created, after it has its place among the others. */
async function created(result, activate, layer) {
  state.maps = state.maps.filter(map => map.id !== result.id).concat(layer ? { ...result, parentId: layer.parent.id } : result);
  following = activate;
  if (activate) state.activeMapId = result.id;
  try { if (layer && !layer.floor) await layer.attach(result.id); } finally { void navigate(result, false); }
}
const layerDefaults = layer => layer ? { name: layer.name, activate: false, gridType: layer.parent.gridType || 'square',
  measureUnit: layer.parent.measureUnit || '', ...(layer.floor ? { visibility: 'gm',
    gridSize: layer.parent.gridSize, imageScale: layer.parent.imageScale, measureValue: layer.parent.measureValue,
    gridOffsetX: layer.parent.gridOffsetX, gridOffsetY: layer.parent.gridOffsetY } : {}) } : {};
let dragged;
/**
 * Where the scene or folder being dragged would go: inside the map under the pointer, or
 * in the folder around it. Nothing when it cannot go there or is already there.
 */
function dropPlace(root, event) {
  if (!dragged || !event.dataTransfer.types.includes("application/x-gravewright-scene")) return;
  const folder = event.target.closest("[data-map-folder]") || root, folderId = folder.dataset.mapFolder || "";
  if (!dragged.mapId) return folderId === dragged.folderId ? undefined : { element: folder, folderId };
  const map = state.maps.find((row) => row.id === dragged.mapId);
  // The arrow and the space around the layers belong to the map that contains them.
  const entry = event.target.closest(".game-directory__scene") || event.target.closest(".game-scene-map")?.querySelector(".game-directory__scene");
  if (!map) return;
  if (entry && state.is_gm) {
    const parentId = entry.dataset.sceneId;
    return parentId !== map.parentId && canContain(state.maps, parentId, map.id) ? { element: entry, parentId } : undefined;
  }
  return map.parentId || (map.groupId || "") !== folderId ? { element: folder, folderId } : undefined;
}
/** Choose the map that contains this one. */
function chooseParent(map) {
  const below = new Set(layersBelow(state.maps, map.id));
  openFormModal(interchangeText('Move into another map'), [
    { name: 'parent', label: interchangeText('Map'), required: true, value: map.parentId || '', options: [{ label: '', value: '' },
      ...state.maps.filter(row => row.id !== map.id && !below.has(row)).map(row => ({ label: row.name, value: row.id }))] },
  ], form => command('layer', { mapId: map.id, parentId: form.elements.parent.value }),
  { key: 'map-layer', submitLabel: interchangeText('Move') });
}
function createScene(groupId = "", layer) {
  if (!state.is_gm) return;
  if (dialog?.close) dialog.close(); else dialog?.remove();
  const el = clone("create");
  if (layer?.floor) {
    el.setAttribute('aria-label', interchangeText('Create floor map'));
    el.querySelector('header strong').textContent = interchangeText('Create floor map');
  }
  dialog = el;
  el.querySelector("header button").onclick = () => el.close();
  el.querySelector('[data-map-create="upload"]').onclick = () => upload(groupId, layer);
  el.querySelector('[data-map-create="empty"]').onclick = () => emptyMap(groupId, layer);
  el.querySelector('[data-map-create="uvtt"]').onclick = () => {
    el.close(); dialog = openUniversalVtt({ campaignId: campaign, folderId: groupId, t: interchangeText, name: layer?.name,
      layer: layer?.target, onImported: layer && (result => created(result.scene, false, layer)) });
  };
  const builder = new URL(`/game/${campaign}/map-builder`, window.location.origin);
  if (groupId) builder.searchParams.set("folder", groupId);
  const link = el.querySelector('[data-map-create="builder"]');
  link.href = builder.href;
  if (layer) link.onclick = async event => {
    event.preventDefault();
    if (link.ariaBusy === 'true') return;
    link.ariaBusy = 'true';
    try { await buildLayer(layer); } catch (cause) { el.close(); error(cause.message); } finally { link.ariaBusy = 'false'; }
  };
  mountModal(el);
}
/** Open a new Map Builder project whose scene will take its place inside the larger map. */
async function buildLayer({ parent, opener, name, target }) {
  const { newDocument } = await import('./builder/model.js'), project = crypto.randomUUID();
  const document = newDocument(name || interchangeText('Untitled map'), { layerName: interchangeText('Layer 1') });
  if (parent.gridType?.startsWith('hex-')) document.gridType = parent.gridType;
  await builderHttp.post(`/api/containers/${campaign}/map-builder/projects/${project}`, { request_id: crypto.randomUUID(),
    expected_version: 0, folder_id: parent.groupId || null, document, layer: target || { parentId: parent.id, ...opener } });
  window.location.assign(`/game/${campaign}/map-builder?project=${project}`);
}
function activateSelected(map) {
  const el = form('activate', async el => {
    const playerIds = [...el.querySelectorAll('[data-player-choices] input:checked')].map(input => input.value);
    if (!playerIds.length) throw Error(interchangeText('Select one or more players.'));
    await command('activate', {mapId: map.id, playerIds});
  });
  const sceneName = el.querySelector('[data-activation-scene]');
  sceneName.translate = false; sceneName.textContent = map.name;
  const choices = el.querySelector('[data-player-choices]');
  for (const player of state.players || []) {
    const label = document.createElement('label');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox'; checkbox.value = player.id;
    const dot = playerDot(player);
    dot.removeAttribute('role'); dot.removeAttribute('aria-label'); dot.setAttribute('aria-hidden', 'true');
    const name = document.createElement('span'); name.translate = false; name.textContent = player.name;
    label.append(checkbox, dot, name);
    choices.append(label);
  }
  choices.onchange = () => { el.querySelector('[type=submit]').disabled = !choices.querySelector('input:checked'); };
}
function playerDot(player) {
  const dot = document.createElement('span');
  dot.translate = false;
  dot.className = 'game-scene-player-dot'; dot.dataset.playerId = player.id;
  dot.style.backgroundColor = player.color;
  dot.title = player.name; dot.setAttribute('role', 'img'); dot.setAttribute('aria-label', player.name);
  return dot;
}
function emptyMap(groupId = "", layer) {
  let signature, requestId;
  const el = form("empty", async el => {
    const payload = { ...values(el), ...(layer?.target ? { layer: layer.target } : {}) };
    const next = JSON.stringify(payload);
    if (next !== signature) { signature = next; requestId = crypto.randomUUID(); }
    const result = await builderHttp.post(`/api/containers/${campaign}/scene-empty`, { ...payload, requestId });
    await created(result, payload.activate, layer);
  });
  populate(el, { ...defaults, name: interchangeText('Empty map'), color: '#354b66', width: 1400, height: 1400, ...layerDefaults(layer), groupId });
}
function upload(groupId = "", layer) {
  const el = form(
    "upload",
    (form) =>
      new Promise((resolve, reject) => {
        const file = form.querySelector("input[type=file]").files[0];
        if (!file) {
          reject(new Error("Choose a map image."));
          return;
        }
        const data = values(form),
          body = new FormData();
        body.append("name", data.name);
        body.append("map", file);
        body.append("settings", JSON.stringify(data));
        body.append("activate", String(data.activate));
        if (layer?.target) body.append('layer', JSON.stringify(layer.target));
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `/api/containers/${campaign}/scene-upload`);
        xhr.setRequestHeader("X-CSRF-Token", decodeURIComponent(csrf()));
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable)
            form.querySelector("[data-upload-label]").textContent =
              labels.mapUploading.replace(
                "{percent}",
                Math.round((e.loaded / e.total) * 100),
              );
        };
        xhr.onload = () => {
          let result;
          try {
            result = JSON.parse(xhr.responseText);
          } catch {
            reject(new Error(labels.mapFailed));
            return;
          }
          if (xhr.status < 200 || xhr.status >= 300) {
            reject(new Error(result.error || labels.mapFailed));
            return;
          }
          created(result, data.activate, layer).then(() => resolve(result), reject);
        };
        xhr.onerror = () => reject(new Error("Could not upload the map."));
        xhr.send(body);
      }),
  );
  populate(el, { ...defaults, ...layerDefaults(layer), groupId });
  const input = el.querySelector("input[type=file]"),
    button = el.querySelector("button[type=submit]");
  button.disabled = true;
  el.querySelector(".game-scene-editor__file").onclick = () => input.click();
  input.onchange = () => {
    el.querySelector("em").textContent = input.files[0]?.name || labels.noFile;
    if (input.files[0] && !el.elements.name.value)
      el.elements.name.value = input.files[0].name.replace(/\.[^.]+$/, "");
    button.disabled = !input.files.length || !el.elements.name.value.trim();
  };
  el.elements.name.oninput = () =>
    (button.disabled = !input.files.length || !el.elements.name.value.trim());
}
function settings(map) {
  let initialView = map.initialView;
  let environmentVersion, originalLighting;
  const el = form("settings", async (el) => {
    const {lightingMode, darkness, lightsOut, ...settings} = values(el);
    const lighting = {mode: lightingMode, darkness, lights_out: lightsOut};
    return command("update", {
      mapId: map.id,
      version: map.version,
      settings: { ...settings, initialView },
      ...(JSON.stringify(lighting) === originalLighting ? {} : {lighting, environmentVersion}),
    });
  });
  populate(el, { ...defaults, ...map });
  const save = el.querySelector('[type=submit]');
  save.disabled = true;
  el.querySelector('.table-modal-body').inert = true;
  void fetch(`/api/maps/${map.id}/state`, {cache: 'no-store'}).then(async response => {
    if (!response.ok) throw Error(labels.mapFailed);
    const state = await response.json();
    if (!el.isConnected) return;
    environmentVersion = state.version;
    const lighting = state.lighting;
    el.elements.lightingMode.querySelector('[value=dynamic]').disabled = !state.capabilities?.dynamicLighting;
    el.elements.lightingMode.value = lighting.mode;
    el.elements.darkness.value = lighting.darkness;
    el.elements.lightsOut.checked = lighting.lights_out;
    originalLighting = JSON.stringify({mode: lighting.mode, darkness: lighting.darkness, lights_out: lighting.lights_out});
    el.querySelector('[data-darkness-value]').textContent = Math.round(lighting.darkness * 100) + '%';
    save.disabled = false;
    el.querySelector('.table-modal-body').inert = false;
  }).catch(cause => { if (el.isConnected) { const alert = el.querySelector('[role=alert]'); alert.textContent = cause.message; alert.hidden = false; } });
  el.elements.darkness.oninput = () => { el.querySelector('[data-darkness-value]').textContent = Math.round(el.elements.darkness.value * 100) + '%'; };
  el.querySelector("[data-settings-title]").textContent =
    labels.editSceneTitle.replace("{name}", map.name);
  el.querySelector("[data-current-view]").onclick = () => {
    initialView = board?.viewport();
    const status = el.querySelector('[data-view-status]');
    status.textContent = modalText('Current view captured. Save to apply.');
    status.hidden = false;
  };
  el.querySelector('[data-current-view]').disabled = current?.id !== map.id;
  const calibrate = el.querySelector("[data-calibrate]");
  calibrate.disabled = current?.id !== map.id;
  calibrate.onclick = async () => {
    const module = await import("./calibration.js");
    el.suspend();
    show(el, false);
    calibration = module.calibrate(
      boardNode.querySelector(".game-board__surface"),
      board,
      map,
      Number(el.elements.imageScale.value),
      el.elements.gridType.value,
      (result) => {
        if (result)
          for (const [key, value] of Object.entries(result)) {
            let input = el.querySelector(`[name=${key}]`);
            if (!input) {
              input = document.createElement("input");
              input.type = "hidden";
              input.name = key;
              el.append(input);
            }
            if (input.type === "checkbox") input.checked = value;
            else input.value = value;
          }
        show(el, true);
        el.resume();
      },
    );
  };
}
function folderForm(parentId = "", existing) {
  const el = form("folder-form", async (el) => {
    await command(existing ? "folder-update" : "folder-create", {
      ...values(el),
      folderId: existing?.id,
      parentId,
    });
    if (!existing && parentId) {
      try { localStorage.setItem(closedKey + "." + parentId, "true"); } catch {}
      tree();
    }
  });
  if (existing || parentId) {
    const title = existing ? "Edit folder" : "Create folder";
    el.setAttribute("aria-label", title);
    el.querySelector("header strong").textContent = title;
  }
  if (existing) {
    el.elements.label.value = existing.label;
    el.elements.color.value = existing.color;
    el.elements.picker.value = existing.color;
    el.querySelector("button[type=submit]").textContent = "Save changes";
  }
  el.elements.picker.oninput = (e) =>
    (el.elements.color.value = e.target.value);
  el.elements.color.oninput = (e) =>
    (el.elements.picker.value = e.target.value);
}
function context(event, items) {
  event.preventDefault();
  event.stopPropagation();
  menu?.close();
  const source = event.currentTarget;
  const owner = source.ownerDocument;
  const view = owner.defaultView;
  const bounds = source.getBoundingClientRect();
  const x = Number.isFinite(event.clientX) ? event.clientX : bounds.left + 16;
  const y = Number.isFinite(event.clientY) ? event.clientY : bounds.bottom;
  const element = owner.createElement("menu");
  menu = element;
  element.className = "gw-folder-menu directory-context-menu";
  element.style.zIndex = "1500";
  element.setAttribute("role", "menu");
  element.style.left =
    Math.max(8, Math.min(x, view.innerWidth - 205)) + "px";
  element.style.top =
    Math.max(8, Math.min(y, view.innerHeight - 170)) + "px";
  const icons = {
    "Add subfolder": "FolderPlus",
    "Edit folder": "PencilSimple",
    "Delete folder": "Trash",
    [labels.newScene]: "Plus",
    [labels.activateScene]: "Broadcast",
    [labels.navigateScene]: "NavigationArrow",
    [sceneText.preview]: 'Eye',
    [sceneText.activate]: 'Broadcast',
    [sceneText.preload]: 'DownloadSimple',
    [interchangeText('Scene settings')]: "PencilSimple",
    [sceneText.activateSelected]: "UserFocus",
    [sceneText.exportUniversal]: "Export",
    [sceneText.editBuilder]: "MapTrifold",
    [sceneText.addLayer]: "Stack",
    [sceneText.moveLayer]: "ArrowElbowDownRight",
    [sceneText.detachLayer]: "ArrowUpRight",
    Permissions: "UsersThree",
    [labels.removeScene]: "Trash",
  };
  for (const [label, action, hook] of items) {
    const button = owner.createElement("button");
    button.type = "button";
    button.setAttribute("role", "menuitem");
    if (hook) button.dataset[hook] = '';
    if (icons[label])
      button.append(
        document
          .getElementById("map-icons")
          .content.querySelector(`[data-map-icon="${icons[label]}"]`)
          .firstElementChild.cloneNode(true),
      );
    button.append(document.createTextNode(label));
    if (label === labels.removeScene)
      button.className = "gw-folder-menu__danger";
    button.onclick = async (e) => {
      e.stopPropagation();
      try {
        if ((await action(button)) !== false) element.close();
      } catch (cause) {
        error(cause.message);
      }
    };
    element.append(button);
  }
  element.oncontextmenu = (e) => {
    e.preventDefault();
    e.stopPropagation();
  };
  const closeOnEscape = (event) => {
    if (event.key !== 'Escape' || event.isComposing) return;
    event.preventDefault();
    event.stopPropagation();
    element.close();
    if (source.isConnected) source.focus({ preventScroll: true });
  };
  element.onkeydown = (e) => {
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) {
      e.preventDefault();
      const buttons = [...element.querySelectorAll("button")],
        index = buttons.indexOf(owner.activeElement);
      buttons[
        e.key === "Home"
          ? 0
          : e.key === "End"
            ? buttons.length - 1
            : (index + (e.key === "ArrowUp" ? -1 : 1) + buttons.length) %
              buttons.length
      ].focus();
    }
  };
  element.close = () => {
    owner.removeEventListener('click', element.close);
    view.removeEventListener('keydown', closeOnEscape, true);
    view.removeEventListener('pagehide', element.close);
    element.remove();
    if (menu === element) menu = undefined;
  };
  owner.addEventListener('click', element.close);
  view.addEventListener('keydown', closeOnEscape, true);
  view.addEventListener('pagehide', element.close, {once: true});
  owner.body.append(element);
  const rect = element.getBoundingClientRect();
  element.style.left =
    Math.max(
      8,
      Math.min(parseFloat(element.style.left), view.innerWidth - rect.width - 8),
    ) + "px";
  element.style.top =
    Math.max(
      8,
      Math.min(parseFloat(element.style.top), view.innerHeight - rect.height - 8),
    ) + "px";
  element.querySelector('button')?.focus({preventScroll: true});
}
function deleteFolder(folder) {
  confirmRemoval({ title: "Delete folder", name: folder.label, fields: [{
    name: "contents", label: modalText("How do you want to remove it?"), options: [
      { value: "", label: modalText("Folder only") }, { value: "all", label: modalText("Folder and all contents") },
    ],
  }], action: (form) => command("folder-delete", { folderId: folder.id, recursive: form.elements.contents.value === "all" }) });
}
function tree() {
  if (!panel) return;
  const root = panel.querySelector("[data-map-tree]");
  root.replaceChildren();
  const query = panel.querySelector("input[type=search]").value;
  const view = directoryView(
    state.folders.map((f) => ({ ...f, name: f.label })),
    state.maps.map((m) => ({ ...m, folderId: m.groupId })),
    query,
  );
  // A map and its layers count as one.
  const counts = directoryView(state.folders.map((f) => ({ ...f, name: f.label })),
    state.maps.filter((m) => !state.maps.some((other) => other.id === m.parentId)).map((m) => ({ ...m, folderId: m.groupId })), "").counts;
  // A layer that matches the search brings the maps that contain it.
  const shown = new Set(state.maps.filter((m) => view.visibleEntries.has(m.id))
    .flatMap((m) => layerPath(state.maps, m.id).map((row) => row.id)));
  const maps = state.maps.filter((m) => shown.has(m.id)),
    visible = view.visibleFolders;
  function draw(host, parent = "", depth = 0) {
    host.dataset.mapFolder = parent;
    for (const f of state.folders.filter(
      (f) => (f.parentId || "") === parent && (!query || visible.has(f.id)),
    )) {
      const el = document
        .getElementById("journal-folder")
        .content.firstElementChild.cloneNode(true);
      el.style.setProperty("--folder-color", f.color);
      el.dataset.mapFolder = f.id;
      el.querySelector(".gw-folder__label").textContent = f.label;
      el.querySelector(".gw-folder__count").textContent = counts.get(f.id);
      const toggle = el.querySelector(".gw-folder__toggle"),
        expanded = !!query || expandedFolder(f.id);
      toggle.setAttribute("aria-expanded", String(expanded));
      el.classList.toggle("gw-folder--open", expanded);
      show(el.querySelector(".gw-folder__content"), expanded);
      toggle.onclick = () => {
        try {
          localStorage.setItem(closedKey + "." + f.id, String(!expanded));
        } catch {}
        tree();
      };
      toggle.draggable = true;
      toggle.ondragstart = (e) => {
        dragged = { folderId: f.id };
        e.dataTransfer.setData("application/x-gravewright-scene", JSON.stringify(dragged));
      };
      const buttons = el.querySelectorAll(".gw-folder__actions button");
      buttons[0].title = labels.newScene;
      buttons[0].onclick = () => createScene(f.id);
      buttons[1].hidden = depth >= 2;
      buttons[1].onclick = () => folderForm(f.id);
      toggle.oncontextmenu = (e) =>
        context(e, [
          [labels.newScene, () => createScene(f.id)],
          ...(depth < 2 ? [["Add subfolder", () => folderForm(f.id)]] : []),
          ["Edit folder", () => folderForm(f.parentId, f)],
          ["Permissions", () => openPermissions('scene-folders', f.id)],
          ["Delete folder", () => deleteFolder(f)],
        ]);
      draw(el.querySelector(".directory-tree"), f.id, depth + 1);
      host.append(el);
    }
    const list = document.createElement("div");
    list.className = "game-scene-list";
    host.append(list);
    entries(list, maps.filter((m) => (m.groupId || "") === parent && !shown.has(m.parentId)));
  }
  function entries(list, rows) {
    for (const map of rows) {
      const el = clone("entry");
      el.dataset.sceneId = map.id;
      el.onclick = () => navigate(map);
      if (state.is_gm) el.onpointerenter = () => approach(map);
      el.querySelector("strong").textContent = map.name;
      el.querySelector("strong").title = map.name;
      if (map.floor && Number.isFinite(map.floor.bottom)) {
        const floor = document.createElement('small'); floor.dataset.sceneFloor = '';
        floor.textContent = interchangeText('Floor {bottom}–{top}', map.floor);
        el.append(floor);
      }
      const builderProjectId = state.is_gm ? map.builderProjectId : null;
      if (builderProjectId) {
        el.dataset.sceneBuilderOrigin = '';
        const icon = el.querySelector('svg');
        icon.removeAttribute('aria-hidden');
        icon.setAttribute('role', 'img');
        icon.setAttribute('aria-label', 'MapBuilder');
      }
      show(el.querySelector("[data-broadcast]"), !state.is_gm && map.id === state.activeMapId);
      el.querySelector('[data-broadcast]').textContent = interchangeText('Active for players');
      if (state.is_gm) {
        const audience = document.createElement('span'); audience.className = 'game-scene-audience';
        if (map.id === current?.id) {
          const gm = document.createElement('span'); gm.className = 'game-scene-gm';
          gm.textContent = interchangeText('GM'); gm.title = interchangeText('Your current scene'); audience.append(gm);
        }
        for (const player of state.players || []) if (player.sceneId === map.id) audience.append(playerDot(player));
        el.append(audience);
      }
      if (preparing === map.id || prepared?.id === map.id && prepared.version === map.version) {
        const badge = document.createElement('small'); badge.dataset.scenePrepared = '';
        badge.textContent = preparing === map.id ? sceneText.loading : sceneText.ready;
        el.append(badge);
      }
      el.classList.toggle("gw-folder-item--active", map.id === current?.id);
      el.draggable = true;
      el.ondragstart = (e) => {
        dragged = { mapId: map.id };
        e.dataTransfer.setData("application/x-gravewright-scene", JSON.stringify(dragged));
      };
      el.oncontextmenu = (e) =>
        context(e, [
          [
            sceneText.activate,
            async () => {
              await command("activate", { mapId: map.id });
            },
          ],
          ...(state.is_gm && state.players?.length ? [[sceneText.activateSelected, () => activateSelected(map)]] : []),
          [sceneText.preview, () => navigate(map)],
          [sceneText.preload, () => prepare(map)],
          [interchangeText('Scene settings'), () => settings(map)],
          [sceneText.exportUniversal, () => openUniversalVtt({ campaignId: campaign, sceneId: map.id, t: interchangeText })],
          ...(state.is_gm ? [[sceneText.editBuilder, async button => {
            button.disabled = true; button.setAttribute('aria-busy', 'true');
            try { return await editWithBuilder(map); }
            finally { button.disabled = false; button.removeAttribute('aria-busy'); }
          }, 'sceneBuilderEdit']] : []),
          ...(state.is_gm ? [
            [interchangeText('Add floor'), () => floorActions.add(map)],
            [interchangeText('Floor openings'), () => floorActions.openings(map)],
            [interchangeText('Stairs'), () => floorActions.stairs(map)],
            [interchangeText(map.floor?.bottom !== undefined ? 'Floor settings' : 'Configure as floor'), () => floorActions.configure(map)],
            ...(map.floor?.bottom !== undefined ? [[interchangeText('Remove floor relationship'), () => floorActions.unlink(map)]] : []),
            ...(floorActions.canTransfer(map) ? [[interchangeText('Transfer tokens here'), () => floorActions.transfer(map)]] : []),
            ...(map.sceneLevels?.length ? [
              [interchangeText('View existing floor'), () => floorActions.legacy(map)],
              [interchangeText('Convert existing levels to maps'), () => floorActions.convert(map)],
            ] : []),
            [sceneText.addLayer, () => createLayer(map.id)],
            [sceneText.moveLayer, () => chooseParent(map)],
            ...(map.parentId ? [[sceneText.detachLayer, () => command('layer', { mapId: map.id, parentId: null })]] : []),
          ] : []),
          ["Permissions", () => openPermissions('scenes', map.id)],
          [
            labels.removeScene,
            () => void confirmRemoval({ title: "Remove scene", name: map.name,
              text: "Remove this scene? The original map, tiles and chunks will be permanently deleted.",
              action: () => command("delete", { mapId: map.id }) }),
          ],
        ]);
      el.onkeydown = event => {
        if (event.key === 'ContextMenu' || event.key === 'F10' && event.shiftKey) {
          el.oncontextmenu(event);
        }
      };
      const layers = maps.filter((m) => m.parentId === map.id).sort((a, b) =>
        (a.floor?.bottom ?? Infinity) - (b.floor?.bottom ?? Infinity) || a.name.localeCompare(b.name));
      if (!layers.length) { list.append(el); continue; }
      const box = document.createElement("div"), toggle = document.createElement("button"), open = !!query || expandedLayers(map);
      box.className = "game-scene-map";
      toggle.type = "button"; toggle.className = "game-scene-map__toggle"; toggle.dataset.mapLayers = map.id;
      toggle.title = interchangeText('Map layers'); toggle.setAttribute("aria-label", `${interchangeText('Map layers')}: ${map.name}`);
      toggle.setAttribute("aria-expanded", String(open));
      toggle.append(mapIcon("CaretRight"));
      toggle.onclick = () => {
        try { localStorage.setItem(layersKey + "." + map.id, String(!open)); } catch { /* Kept as it is. */ }
        tree();
      };
      box.append(toggle, el);
      if (open) {
        const inner = document.createElement("div"); inner.className = "game-scene-list";
        entries(inner, layers); box.append(inner);
      }
      list.append(box);
    }
  }
  draw(root);
  trail();
}
const mapIcon = (name) => document.getElementById("map-icons").content.querySelector(`[data-map-icon="${name}"]`).firstElementChild.cloneNode(true);
let deepest, trailed;
/** The maps in the trail: every one for the GM, the ones opened to players for a player. */
const trailMaps = () => state.is_gm ? state.maps : state.layers || [];
/** The server answers a player with the new scene, and the board follows it. */
async function travel(map, button) {
  if (button.ariaBusy === 'true') return;
  button.ariaBusy = 'true';
  try { await command('navigate', { mapId: map.id }); }
  catch (cause) { error(cause.message); } finally { button.ariaBusy = 'false'; }
}
/**
 * The way from the largest map to the current one. After going up, the maps below stay
 * in it, so that going back down takes one click. Each arrow lists the maps inside.
 */
function trail() {
  const nav = document.querySelector("[data-map-trail]");
  if (!nav) return;
  const maps = trailMaps(), go = (map, button) => { if (map.id !== current?.id) return state.is_gm ? navigate(map) : travel(map, button); };
  if (!layerPath(maps, deepest).some((map) => map.id === current?.id)) deepest = current?.id;
  const path = current ? layerPath(maps, deepest) : [];
  const inside = (map) => maps.filter((row) => row.parentId === map.id);
  // Rebuilding only on a change keeps the focus and the hover.
  const shown = JSON.stringify([current?.id, path.map((map) => [map.id, map.name, inside(map).length])]);
  if (shown === trailed) return;
  trailed = shown;
  const focused = nav.contains(document.activeElement) ? document.activeElement.dataset.trailMap : undefined;
  nav.hidden = path.length < 2 && !(path[0] && inside(path[0]).length);
  nav.replaceChildren();
  if (nav.hidden) return;
  let below = false;
  for (const map of path) {
    const button = document.createElement("button"), text = document.createElement("span");
    button.type = "button"; button.title = text.textContent = map.name; button.append(text);
    button.dataset.trailMap = map.id; button.translate = false;
    button.toggleAttribute("data-trail-below", below);
    button.onclick = () => void go(map, button);
    if (state.is_gm) button.onpointerenter = button.onfocus = () => approach(map);
    if (map.id === current.id) { button.setAttribute("aria-current", "page"); below = true; }
    nav.append(button);
    if (!inside(map).length) continue;
    const arrow = document.createElement("button"), label = interchangeText('Maps inside {name}', { name: map.name });
    arrow.type = "button"; arrow.title = label; arrow.setAttribute("aria-label", label); arrow.setAttribute("aria-haspopup", "menu");
    arrow.dataset.trailLayers = map.id; arrow.append(mapIcon("CaretRight"));
    arrow.onclick = (event) => {
      const box = arrow.getBoundingClientRect(), rows = inside(map);
      context({ currentTarget: arrow, clientX: box.left, clientY: box.bottom + 4, preventDefault() { event.preventDefault(); }, stopPropagation() { event.stopPropagation(); } },
        rows.map((row) => [row.name, (item) => go(row, item)]));
      if (state.is_gm) menu.querySelectorAll("button").forEach((item, index) => { item.onpointerenter = () => approach(rows[index]); });
    };
    nav.append(arrow);
  }
  if (focused) nav.querySelector(`[data-trail-map="${focused}"]`)?.focus();
}
// What was last fetched ahead of a click, and where the GM left each map.
const early = new Map(), views = new Map();
let moving, still;
const viewOf = map => {
  const left = views.get(map.id);
  return left?.version === map.version ? left.view : map.initialView;
};
const readMap = async (map, path) => {
  const response = await fetch(`/api/maps/${map.id}/${path}`, {cache: 'no-store'});
  if (!response.ok) throw Error(labels.mapFailed);
  return response.json();
};
/** Fetch a map that the pointer or the focus is on, so that opening it takes no wait. */
function approach(map) {
  if (!map || map.id === current?.id || performance.now() - early.get(map.id)?.at < 4000) return;
  const entry = { levelId: map.levelId, at: performance.now(), manifest: readMap(map, 'manifest'), state: readMap(map, 'state') };
  early.set(map.id, entry);
  // Speculation may fail; opening the map reads it again.
  entry.state.catch(() => early.delete(map.id));
  Promise.all([entry.manifest, import('./vendor/board.js')]).then(([manifest, { preloadScene }]) => {
    const frame = document.querySelector('.game-table__scene-frame');
    return preloadScene(manifest, { width: frame.clientWidth, height: frame.clientHeight }, viewOf(map)).done;
  }).catch(() => {});
}
/** Keep the picture of the map that is leaving until the next one is drawn. */
function freeze() {
  const surface = boardNode?.querySelector('.game-board__surface'), picture = board?.still();
  if (!picture) return;
  still?.remove();
  still = document.createElement('div');
  still.className = 'map-still'; still.inert = true; still.setAttribute('aria-hidden', 'true');
  for (const child of surface.children) still.append(child.tagName === 'CANVAS' ? picture : child.cloneNode(true));
}
/** Going down a layer moves into the old picture, going up moves away from it. */
async function reveal(from, to, at) {
  const leaving = still;
  if (!leaving) return;
  await board?.settled();
  if (leaving !== still) return;
  still = undefined;
  const maps = trailMaps(), down = from && layerPath(maps, to.id).some(map => map.id === from.id), up = from && layerPath(maps, from.id).some(map => map.id === to.id);
  if (at) {
    const box = leaving.getBoundingClientRect();
    leaving.style.transformOrigin = `${at.x - box.left}px ${at.y - box.top}px`;
  }
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  leaving.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: calm ? 'none' : down ? 'scale(1.6)' : up ? 'scale(.7)' : 'none' }],
    { duration: 260, easing: 'ease-out', fill: 'forwards' }).finished.catch(() => {}).finally(() => leaving.remove());
}
async function navigate(map, privateView = true, at) {
  if (!panel) return;
  cancelPreparation();
  if (prepared?.id === map?.id) { prepared = undefined; clearTimeout(preparedTimer); }
  const previous = { current, following }, asked = privateView && state.is_gm;
  // The map is read while the server records the choice, and the trail answers at once.
  const recorded = asked ? command("navigate", { mapId: map?.id === state.activeMapId ? null : (map?.id || null) }) : undefined;
  if (asked) {
    const choice = moving = { id: map?.id };
    const done = () => { if (moving === choice) moving = undefined; };
    recorded.then(done, done);
  }
  calibration?.();
  calibration = undefined;
  if (privateView) following = map?.id === state.activeMapId;
  current = map;
  // A floor owns its controllers and revisions. Retire them before reading the
  // next floor so late responses and selections cannot affect its contents.
  if (board && boardMapId === map?.id && boardLevelId !== (map.levelId ?? null)) {
    tokens?.destroy(); tokens = undefined;
    layers?.destroy(); layers = undefined;
    boardNode.hidden = true;
  }
  window.gravewrightRealtime.chatScope(map?.id);
  mergePatch({ _hasMap: !!map });
  tree();
  const version = ++generation;
  try { if (!map) await recorded; } catch (cause) { error(cause.message); }
  if (!map) {
    sceneRestored();
    window.dispatchEvent(new CustomEvent("gravewright:module-scene"));
    window.gravewrightRealtime.mapLayers(null);
    boardMapId = undefined;
    tokens?.destroy();
    tokens=undefined;
    layers?.destroy();
    layers = undefined;
    window.gravewrightRealtime.stopViewport();
    board?.destroy();
    board = undefined;
    boardNode?.remove();
    boardNode = undefined;
    show(document.querySelector(".game-table__empty-scene"), true);
    return;
  }
  try {
    // Network reads and module loading are independent; avoid a startup waterfall.
    const ahead = early.get(map.id);
    early.delete(map.id);
    const read = ahead?.levelId === map.levelId && performance.now() - ahead?.at < 4000 ? path => ahead[path].catch(() => readMap(map, path)) : path => readMap(map, path);
    const [manifest, layerState, {createBoard}, {createLayers}, {createTokens}] = await Promise.all([
      read('manifest'), read('state'), import('./vendor/board.js'), import('./layers.js'),
      import('/static/gravewright_tokens/workspace.js'),
      recorded?.catch(cause => {
        // The map on the screen is still the previous one.
        if (version === generation) { ({ current, following } = previous); window.gravewrightRealtime.chatScope(current?.id); tree(); }
        throw cause;
      }),
    ]);
    if (version !== generation || (layerState.levelId ?? null) !== (map.levelId ?? null) || (manifest.floorId ?? null) !== (map.levelId ?? null)) return;
    const grid = {
      type: map.gridType,
      width: manifest.width,
      height: manifest.height,
      cellSize: map.gridSize * map.imageScale,
      offsetX: (map.gridOffsetX || 0) * map.imageScale,
      offsetY: (map.gridOffsetY || 0) * map.imageScale,
      color: map.gridColor,
      opacity: map.gridOpacity,
      visible: map.gridVisible,
    };
    const options = {
      manifest,
      grid,
      state: layerState,
      label: state.is_gm ? map.name : interchangeText('Scene'),
      initialView: board && boardMapId === map.id ? board.viewport() : state.is_gm ? viewOf(map) : map.initialView,
      gm: state.is_gm,
      interactivePieces: false,
      tool: getPath("_tool"),
    };
    if (board && layers && tokens && boardMapId === map.id && boardLevelId === (map.levelId ?? null)) {
      await board.update(options);
      if (version !== generation) return;
      tokens?.setMap(map);
      tokens?.update(layerState);
      layers?.setMap(map);
      layers?.update(layerState);
      sceneRestored();
      window.dispatchEvent(new Event("gravewright:module-scene"));
      return;
    }
    // A player's state no longer has the map that was left.
    const leaving = state.maps.find(row => row.id === boardMapId) || (previous.current?.id === boardMapId ? previous.current : undefined);
    if (leaving && board?.viewport()) views.set(leaving.id, { version: leaving.version, view: { ...board.viewport() } });
    if (boardMapId !== map.id) freeze();
    tokens?.destroy();
    tokens=undefined;
    layers?.destroy();
    layers = undefined;
    window.gravewrightRealtime.stopViewport();
    board?.destroy({preservePrefetch: true});
    board = undefined;
    boardMapId = undefined;
    boardNode?.remove();
    boardNode = clone("board");
    if (still) boardNode.append(still);
    document.querySelector(".game-table__scene-frame").append(boardNode);
    show(document.querySelector(".game-table__empty-scene"), false);
    if (version !== generation) return;
    board = createBoard(
      boardNode.querySelector(".game-board__surface"),
      options,
      (type, ...args) => {
        if (type === "region") window.gravewrightRealtime.sceneViewport(args[0], args[1]);
        if (type === "assetDrop") void window.gravewrightRealtime.mapCommand("objects", {mapId:map.id,area:"images",action:"create",data:{asset_id:args[0].assetId,x:args[0].x,y:args[0].y}}).then(()=>layers?.read()).catch(cause=>error(cause.message));
        if (type === "cardDrop") window.dispatchEvent(new CustomEvent("gravewright:cards-drop",{detail:args[0]}));
        if (type === "ping") window.gravewrightMaps.ping(args[0], args[1]);
        if (type === "viewport")
          window.dispatchEvent(
            new CustomEvent("gravewright:map-viewport", { detail: args[0] }),
          );
      },
    );
    boardMapId = map.id;
    boardLevelId = map.levelId ?? null;
    await board.ready;
    if (version !== generation) return;
    if (version !== generation) return;
    layers = createLayers(
      boardNode.querySelector(".game-board__surface"),
      board,
      map,
      state.is_gm,
      layerState,
    );
    if(version!==generation)return;
    tokens=createTokens(boardNode.querySelector('.game-board__surface'),board,map,state.is_gm,layerState);
    window.gravewrightRealtime.mapLayers(map.id);
    sceneRestored();
    window.dispatchEvent(new Event("gravewright:module-scene"));
    void reveal(leaving, map, at);
  } catch (cause) {
    if (version === generation) { still?.remove(); still = undefined; }
    if (version === generation) { error(cause.message); sceneRestored(); }
  }
}
if (panel) {
  panel.onclick = (e) => {
    const action = e.target.closest("[data-map-panel]")?.dataset.mapPanel;
    if (action === "create") createScene();
    if (action === "folder") folderForm();
    if (action === "close") mergePatch({ _mapsOpen: false });
    if (action === "minimize") panel.classList.toggle("game-panel--minimized");
    if (action === "detach") {
      if (popup && !popup.closed) {
        popup.focus();
        return;
      }
      popup = detachWindow(panel, 'maps-directory', labels.scenes || 'Scenes', {width:377});
    }
  };
  panel.querySelector("input[type=search]").oninput = tree;
  const root = panel.querySelector("[data-map-tree]");
  const aim = (place) => {
    for (const el of root.parentElement.querySelectorAll("[data-scene-drop]")) if (el !== place?.element) delete el.dataset.sceneDrop;
    if (place) place.element.dataset.sceneDrop = place.parentId ? "map" : "folder";
  };
  root.ondragover = (e) => {
    const place = dropPlace(root, e);
    aim(place);
    if (!place) return;
    e.preventDefault(); e.dataTransfer.dropEffect = "move";
  };
  root.ondragleave = (e) => { if (!root.contains(e.relatedTarget)) aim(); };
  root.ondragend = () => { dragged = undefined; aim(); };
  root.ondrop = async (e) => {
    const place = dropPlace(root, e), data = dragged;
    dragged = undefined; aim();
    if (!place) return;
    e.preventDefault();
    try {
      if (place.parentId) {
        // The map that receives another one opens, so the result is in sight.
        try { localStorage.setItem(layersKey + "." + place.parentId, "true"); } catch { /* It stays closed. */ }
        await command("layer", { mapId: data.mapId, parentId: place.parentId });
      } else await command(data.mapId ? "move" : "folder-update", {
        ...data,
        ...(data.mapId ? { groupId: place.folderId } : { parentId: place.folderId }),
      });
    } catch (cause) {
      error(cause.message);
    }
  };
}
window.gravewrightMaps = {
  createScene() {
    if (panel) createScene();
  },
  showDirectory() {
    if (popup && !popup.closed) { popup.focus(); return; }
    restoreWindow(panel);
    mergePatch({ _mapsOpen: true });
    requestAnimationFrame(() => panel.dispatchEvent(new Event('focusin', { bubbles: true })));
    window.gravewrightRealtime.mapsSubscribe();
  },
  toggle() {
    if (popup && !popup.closed) { popup.focus(); return; }
    if (panel.classList.contains('game-panel--minimized')) { restoreWindow(panel); mergePatch({_mapsOpen:true}); return; }
    mergePatch({ _mapsOpen: !getPath("_mapsOpen") });
    requestAnimationFrame(() =>
      panel.dispatchEvent(new Event("focusin", { bubbles: true })),
    );
    window.gravewrightRealtime.mapsSubscribe();
  },
  ping(point, focus) {
    if (current)
      window.gravewrightRealtime.mapPing({
        mapId: current.id,
        ...point,
        focus,
      });
  },
  get current() {
    return current;
  },
  get board() {
    return board;
  },
  /** The scene the board shows, which during a change is not the current one yet. */
  get shown() {
    return board && boardMapId;
  },
  /** The maps of the campaign, for the GM's tools. */
  get scenes() {
    return state.is_gm ? state.maps : [];
  },
  createLayer,
  /** The map being dragged from the scene list, while it is dragged. */
  get dragged() { return state.is_gm && state.maps.find(map => map.id === dragged?.mapId) || undefined; },
  report(message) { error(message); },
  approach(id) { approach(state.maps.find(map => map.id === id)); },
};
window.addEventListener("gravewright:map-ping", (event) => {
  const p = event.detail;
  if (p.mapId === current?.id)
    board?.ping({ x: p.x, y: p.y }, p.focus, p.color);
});
window.addEventListener("click", () => menu?.close());
window.addEventListener("gravewright:connected", () => {
  if (panel) window.gravewrightRealtime.mapsSubscribe();
});
function receiveState(nextState) {
  if (!panel) return;
  state = nextState;
  if (moving && state.is_gm) {
    // This state may be older than the choice that is on its way to the server.
    state.followingActiveMap = !moving.id || moving.id === state.activeMapId;
    state.navigatingMapId = state.followingActiveMap ? null : moving.id;
  }
  mergePatch({ _hasScenes: state.maps.length > 0 });
  following = state.followingActiveMap ?? true;
  const next = state.maps.find(
    (m) =>
      m.id === (following || !state.is_gm ? state.activeMapId : state.navigatingMapId),
  );
  if (!next && current) {
    following = true;
    void navigate(
      state.maps.find((m) => m.id === state.activeMapId),
      false,
    );
  } else if (!next && !current || next?.id !== current?.id || next?.version !== current?.version || next?.levelId !== current?.levelId)
    void navigate(next, false);
  tree();
}
window.addEventListener('gravewright:maps', event => receiveState(event.detail));
const initial = initialContent('maps');
if(initial)receiveState(initial);
window.addEventListener("gravewright:access-revoked", () => {
  builderLifetime.abort();
  clearTimeout(preparedTimer);
  cancelPreparation(); prepared = undefined;
  state = { maps: [], folders: [], activeMapId: null, is_gm: false };
  void navigate(undefined, false);
  tree();
  dialog?.close();
  popup?.close();
});
window.addEventListener("pagehide", () => {
  builderLifetime.abort();
  menu?.close();
  clearTimeout(preparedTimer);
  cancelPreparation();
  calibration?.();
  tokens?.destroy();
    tokens=undefined;
    layers?.destroy();
  board?.destroy();
  popup?.close();
});
window.addEventListener('pageshow', event => {
  // The table renderer and module lifetimes were disposed on pagehide.
  // Rebuild the document when history restores its cached DOM.
  if (event.persisted) window.location.reload();
});
window.addEventListener("click", () => {
  if (board) void board.update({ tool: getPath("_tool") });
});
if (panel && window.gravewrightRealtime)
  window.gravewrightRealtime.mapsSubscribe();
window.addEventListener("gravewright:map-layers", (e) =>
  layers?.update(e.detail),
);

window.addEventListener('gravewright:scene.viewport.ready', ({detail}) => {
  board?.prioritize(detail.region, detail.tiles);
});

window.addEventListener('gravewright:open-scene', ({detail}) => {
  const map=state.maps.find(row=>row.id===detail.id);
  if(map)void navigate(map,true,detail.at);
});
window.addEventListener('gravewright:locate-journal-marker', async ({detail}) => {
  try {
    const map = state.maps.find(row => row.id === detail.sceneId);
    if (!map) return;
    const {gravewright} = await import('/static/gravewright_modules/frontend-api.js');
    // Revalidate the marker through the current member's projection before navigating.
    const layers = await gravewright.maps.layers({mapId:map.id,sceneId:map.id});
    const pin = layers.journalPins?.find(row => row.id === detail.pinId);
    if (!pin) return;
    if (current?.id !== map.id) await navigate(map);
    if (current?.id === map.id) board?.ping({x:pin.x,y:pin.y},true,'#c09a5a');
  } catch (cause) { error(cause.message); }
});
window.addEventListener('gravewright:tool-error', ({detail})=>error(detail.message));
