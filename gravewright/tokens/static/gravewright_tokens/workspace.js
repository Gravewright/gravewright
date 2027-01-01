import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { onForeignDrop } from "/static/gravewright_actors/tree-drag.js";
import { tokenController, createTokenTeleports, createTokenSnapshots, TokenCamera } from "./controller.js";
import { getPath } from "/static/gravewright_web/vendor/datastar-1.0.3.js";
import { node, patchSVG } from "/static/gravewright_maps/layers.js";
import { hexesUnder, hexOutline, isHex } from "/static/gravewright_maps/hex-grid.js";
import { clone, icon, context } from "/static/gravewright_actors/workspace.js";
import { openSheet } from "/static/gravewright_actors/sheet.js";
import { openPermissions } from '/static/gravewright_table/permissions.js';
import { confirmSelectionRemoval } from '/static/gravewright_table/form-modal.js';
import { quickControls, conditionLayout, conditionTooltip, conditionDurationFields } from './quick-controls.js';
import { markerArt, markerLabel } from './death-marker-art.js';
import { lootMarkers } from '/static/gravewright_trade/loot-markers.js';
import { attachTokenConditionsSurfaces } from './conditions-surface.js';
import { moduleMenu, tokensDrawn } from '/static/gravewright_modules/table-hooks.js';
export function createTokens(surface, board, map, gm, initial) {
  const translator = createTranslator(), text = (key, params) => translator.t(key, params);
  const camera = new TokenCamera();
  const teleports = createTokenTeleports();
  const snapshots = createTokenSnapshots();
  const campaign = document.getElementById("table-workspace").dataset.tableId,
    svg = node("svg", {
      class: "token-workspace",
      "aria-label": text("Scene tokens"),
    }),
    status = document.createElement("p");
  status.className = "token-workspace__status";
  status.hidden = true;
  const conditionTip = document.createElement('div');
  conditionTip.className = 'token-condition-tooltip';
  conditionTip.id = 'token-condition-tooltip';
  conditionTip.setAttribute('role', 'tooltip');
  conditionTip.hidden = true;
  surface.append(svg, status, conditionTip);
  const sightNotice = document.createElement('p');
  sightNotice.className = 'game-notice game-notice--danger token-workspace__sight';
  sightNotice.setAttribute('role', 'alert');
  sightNotice.hidden = true;
  if (gm) surface.append(sightNotice);
  // Sent only to the GM, while players' sight is off or cannot be calculated.
  const sightStatus = ({ detail }) => {
    if (detail.mapId !== map.id) return;
    sightNotice.textContent = detail.status === 'off' ? text('Players receive tokens they cannot see: the protection is off in Settings.')
      : detail.status === 'failed' ? text('Could not calculate what players see. They receive only their own tokens.') : '';
    sightNotice.hidden = !sightNotice.textContent;
  };
  window.addEventListener('gravewright:tokens.sight', sightStatus);
  let activeBadge;
  const hideConditionTip = () => { conditionTip.hidden = true; activeBadge = undefined; };
  const showConditionTip = event => {
    const badge = event.target.closest?.('[data-condition-label]');
    if (!badge) return;
    activeBadge = badge;
    conditionTip.textContent = badge.dataset.conditionLabel;
    conditionTip.hidden = false;
    const rect = badge.getBoundingClientRect();
    conditionTip.style.left = Math.max(8, Math.min(window.innerWidth - conditionTip.offsetWidth - 8, rect.left)) + 'px';
    conditionTip.style.top = Math.max(42, rect.top - conditionTip.offsetHeight - 8) + 'px';
  };
  svg.addEventListener('pointerover', showConditionTip);
  svg.addEventListener('focusin', showConditionTip);
  svg.addEventListener('pointerout', hideConditionTip);
  svg.addEventListener('focusout', hideConditionTip);
  let state = initial,
    rows = [],
    readRevision = 0,
    controller,
    closed = false,
    queued = false,
    hover,
    editor,
    editorKey,
    confirmation,
    contextKey,
    sheet,
    sheetId,
    menu,
    lastRender = "",
    lastViewport,
    frame = 0,
    selectionPreview,
    lastStatus;
  function setStatus(message, error = false) {
    message = message ? text(message) : "";
    const hidden = !message, role = error ? 'alert' : 'status';
    if (status.hidden !== hidden) status.hidden = hidden;
    if (status.getAttribute('role') !== role) status.setAttribute('role', role);
    if (lastStatus !== message) {
      lastStatus = message;
      status.textContent = message;
    }
  }
  const repaint = () => {
    if (closed || queued) return;
    queued = true;
    queueMicrotask(() => {
      queued = false;
      if (controller && !closed) paint();
    });
  };
  const grid = () => ({
    cell: map.gridSize * map.imageScale,
    x: (map.gridOffsetX || 0) * map.imageScale,
    y: (map.gridOffsetY || 0) * map.imageScale,
  });
  const props = () => {
    const g = grid(),
      view = board.viewport() || { x: 0, y: 0, scale: 1 };
    return {
      tokens: rows,
      walls: state.walls.map((w) => ({
        ...w,
        x1: w.x1 - g.x,
        y1: w.y1 - g.y,
        x2: w.x2 - g.x,
        y2: w.y2 - g.y,
      })),
      viewport: {
        ...view,
        x: view.x + g.x * view.scale,
        y: view.y + g.y * view.scale,
      },
      containerId: campaign,
      blockId: map.blockId,
      mapId: map.id,
      systemId: state.systemId || document.getElementById("table-workspace").dataset.systemId || "",
      scene: map,
      gm,
      restrictGmMovement: state.lighting.mode === "dynamic" && state.lighting.restrict_gm_movement === true,
      layer: getPath('_layer') || 'game',
      cell: g.cell,
      width: Math.max(0, map.width - g.x),
      height: Math.max(0, map.height - g.y),
      grid: map.gridVisible,
      gridType: map.gridType || "square",
      dynamic: state.lighting.mode === "dynamic",
      measureValue: map.measureValue,
      measureUnit: map.measureUnit,
      tool: ["game", "gm"].includes(getPath("_layer") || "game")
        ? getPath("_tool")
        : "inactive",
    };
  };
  async function read() {
    const revision = ++readRevision;
    const r = await fetch(`/api/containers/${campaign}/maps/${map.id}/tokens`, {
      cache: "no-store",
    });
    if (!r.ok) throw Error("Tokens unavailable.");
    const value = await r.json();
    if (!closed && revision === readRevision && (value.levelId ?? null) === (map.levelId ?? null)) {
      rows = teleports.apply(snapshots.accept(value.tokens), value.teleports);
      controller.update({ tokens: rows });
    }
    return rows;
  }
  const command = async (action, data) => {
    const pending = snapshots.begin();
    try {
      const result = await window.gravewrightRealtime.resourceCommand("tokens", action, {
        ...data,
        mapId: map.id,
      });
      if (result.mapId && result.mapId !== map.id) {
        const transferred = new Set(result.floorTransition?.transferredIds || []);
        return { ...result, tokens: rows.filter(token => !transferred.has(token.id)) };
      }
      if (closed) return result;
      readRevision++;
      return { ...result, tokens: teleports.apply(snapshots.confirm(pending, result.tokens), result.teleports) };
    } finally {
      snapshots.cancel(pending);
    }
  };
  const loot = lootMarkers(surface, gm);
  const showLoot = (tokens, view, g) => loot.update(tokens, token => ({
    x: view.x + (token.gridX + token.cells) * g.cell * view.scale,
    y: view.y + (token.gridY + (token.heightCells ?? token.cells)) * g.cell * view.scale,
    size: token.cells * g.cell * view.scale,
  }));
  // Module elements attached to a token follow it here, during a drag too.
  const showModules = (tokens, view, g) => tokensDrawn({ sceneId: map.id, rows: tokens, place: token => ({
    x: view.x + token.gridX * g.cell * view.scale, y: view.y + token.gridY * g.cell * view.scale,
    width: token.cells * g.cell * view.scale, height: (token.heightCells ?? token.cells) * g.cell * view.scale,
  }), area: token => ({ x: g.x + token.gridX * g.cell, y: g.y + token.gridY * g.cell,
    width: token.cells * g.cell, height: (token.heightCells ?? token.cells) * g.cell }) });
  const quick = quickControls(surface, { campaign, gm, command, read, repaint,
    openSheet: token => controller.call('openSheet', token) });
  const conditionsChanged = () => repaint();
  const combatChanged = () => repaint();
  window.addEventListener('gravewright:combat-state', combatChanged);
  window.addEventListener('storage', conditionsChanged);
  window.addEventListener('gravewright:condition-layout', conditionsChanged);
  controller = tokenController(svg, {
    props: props(),
    repaint,
    read,
    command,
    emit(type, ...args) {
      if (closed) return;
      if (type === "motion")
        window.gravewrightRealtime.tokenDrag({ mapId: map.id, ...args[0] });
      if (type === "hover") {
        if (hover === args[0]) return;
        hover = args[0];
      }
      if (type === "changed") {
        rows = args[0];
        controller?.update({ tokens: rows });
      }
      if (type === "ping") {
        const g = grid();
        window.gravewrightMaps.ping(
          { x: args[0].x + g.x, y: args[0].y + g.y },
          args[1],
        );
      }
      if (type === "refresh") window.gravewrightRealtime.mapLayers(map.id);
      repaint();
    },
  });
  function dialog(v) {
    if (v.editor?.tokens.some(previous => {
      const current = rows.find(token => token.id === previous.id);
      return !current || current.canControl !== previous.canControl
        || current.canOpenSheet !== previous.canOpenSheet || current.linkMode !== previous.linkMode;
    })) { controller.call('closeEditor'); return; }
    const key = v.editor
      ? `${v.editor.mode}:${v.editor.tokens.map((t) => t.id).join(":")}`
      : "";
    if (key !== editorKey) {
      editor?.remove();
      editor = undefined;
      editorKey = key;
      if (v.editor) {
        editor = clone("token-editor");
        const mode = v.editor.mode,
          t = v.editor.tokens[0],
          el = editor,
          form = el.querySelector("form"),
          f = form.elements,
          scale = map.measureValue || 1;
        form.dataset.tokenNativeControls = '';
        const title =
          mode === "vision"
            ? "Token vision"
            : mode === "conditions"
              ? "Conditions"
              : "Configure token";
        el.setAttribute("aria-label", title);
        el.querySelector("header strong").textContent = title;
        el.querySelector("header button").onclick = () =>
          controller.call("closeEditor");
        for (const section of el.querySelectorAll("[data-mode]"))
          section.hidden = section.dataset.mode !== mode;
        el.querySelector("[data-token-name]").textContent =
          v.editor.tokens.length > 1
            ? `${v.editor.tokens.length} tokens selecionados`
            : t.name;
        el.querySelector("[data-range-label]").textContent =
          `Range (${map.measureUnit || "units"})`;
        f.enabled.checked = t.visionEnabled !== false;
        f.range.max = Math.max(60 * scale, (t.visionRange || 0) * scale);
        f.range.step = scale;
        f.range.value = (t.visionRange || 0) * scale;
        const range = () => {
          el.querySelector("output").textContent = Number(f.range.value)
            ? `${Number(Number(f.range.value).toFixed(4))} ${map.measureUnit}`
            : "Unlimited";
          f.unlimited.checked = Number(f.range.value) === 0;
        };
        f.range.oninput = range;
        f.unlimited.onchange = () => {
          f.range.value = Number(f.range.value) === 0 ? 8 * scale : 0;
          range();
        };
        range();
        f.rotation.value = t.rotation || 0;
        f.elevation.value = t.elevation || 0;
        f.locked.checked = !!t.locked;
        f.disposition.value = t.disposition || "neutral";
        f.nameDisplay.value = t.nameDisplay || 'selected-or-hover';
        f.showTurnIndicator.checked = t.showTurnIndicator !== false;
        for (const [slot, color] of [['bar_1', '#4caf50'], ['bar_2', '#3b82f6']]) {
          f[slot + 'Visibility'].value = t.appearance?.bars?.[slot]?.visibility || 'everyone';
          f[slot + 'Color'].value = t.appearance?.bars?.[slot]?.color || color;
        }
        el.querySelector("[data-token-size]").textContent =
          `Size: ${t.cells} × ${t.heightCells ?? t.cells} cells. Defined by the system's character sheet.`;
        for (const c of t.conditions || []) {
          const li = document.createElement("li"),
            span = document.createElement("span"),
            b = document.createElement("button");
          span.textContent = c.label;
          span.title = conditionTooltip(c);
          b.type = "button";
          b.setAttribute("aria-label", "Remove " + c.label);
          b.append(icon("Trash"));
          b.onclick = () =>
            controller.call(
              "command",
              "condition-remove",
              { conditionId: c.condition_id },
              v.editor.tokens.map((t) => t.id),
            );
          li.append(span, b);
          el.querySelector("ul").append(li);
        }
        f.label.required = mode === "conditions";
        f.rotation.required = mode === "configure";
        f.elevation.required = mode === "configure";
        const getDuration = mode === 'conditions' ? conditionDurationFields(el.querySelector('[data-mode="conditions"]')) : () => null;
        form.onsubmit = (e) => {
          e.preventDefault();
          const values =
            mode === "vision"
              ? {
                  enabled: f.enabled.checked,
                  range: Number(f.range.value) / scale,
                }
              : mode === "configure"
                ? {
                    expectedVersion: t.version,
                    values: {
                      rotation: Number(f.rotation.value),
                      elevation: Number(f.elevation.value),
                      locked: f.locked.checked,
                      disposition: f.disposition.value,
                      appearance: {
                        nameDisplay: f.nameDisplay.value,
                        showTurnIndicator: f.showTurnIndicator.checked,
                        bars: Object.fromEntries(['bar_1', 'bar_2'].map(slot => [slot, {
                          visibility: f[slot + 'Visibility'].value,
                          color: f[slot + 'Color'].value,
                        }])),
                      },
                    },
                  }
                : {
                    label: f.label.value,
                  description: f.description.value,
                    kind: f.kind.value,
                    visibility: f.visibility.value,
                    duration: getDuration(),
                  };
          controller.call(
            "command",
            mode === "conditions" ? "condition-add" : mode,
            values,
            v.editor.tokens.map((t) => t.id),
          );
        };
        el.onkeydown = (e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            controller.call("closeEditor");
          }
        };
        if (mode === 'conditions') {
          el.classList.add('token-editor--conditions');
          attachTokenConditionsSurfaces(el, v.editor.tokens, map.id);
          // Owners may manage public markers; hidden markers remain GM-only.
          if (!gm) f.visibility.querySelector('[value="gm"]').disabled = true;
        }
        document.body.append(el);
      }
    }
    if (editor) {
      const native = editor.querySelector('[data-token-native-controls]');
      native.querySelector("fieldset").disabled = v.busy;
      const p = native.querySelector("[role=alert]");
      p.hidden = !v.error;
      p.textContent = v.error;
      native.querySelector("[type=submit]").textContent = v.busy
        ? "Saving…"
        : v.editor.mode === "conditions"
          ? "Add"
          : "Save";
    }
    if (v.confirm && !confirmation) {
      confirmation = confirmSelectionRemoval(v.selected.length, () => controller.call("command", "remove"), "Remove tokens",
        "The actors' original character sheets will be preserved.");
      confirmation?.addEventListener("close", () => { confirmation = undefined; controller.call("closeConfirm"); }, { once: true });
    }
    if (!v.confirm) confirmation?.close(true);
    if (v.sheet?.id !== sheetId) {
      const previousSheet = sheet;
      sheet = undefined;
      sheetId = v.sheet?.id;
      previousSheet?.close();
      if (v.sheet)
        sheet = openSheet(campaign, v.sheet.actorId, v.sheet, gm, () => {
          if (sheetId !== v.sheet.id) return;
          sheetId = undefined;
          sheet = undefined;
          if (!closed) controller.call("closeSheet");
        });
    }
    const ckey = v.context;
    if (ckey) {
      const current = rows.find(token => token.id === ckey.token.id);
      if (!current || current.version !== ckey.token.version || current.canControl !== ckey.token.canControl
          || current.canOpenSheet !== ckey.token.canOpenSheet || current.linkMode !== ckey.token.linkMode) {
        menu?.remove(); controller.call('closeContext'); return;
      }
    }
    if (ckey !== contextKey) {
      contextKey = ckey;
      menu?.remove();
      if (v.context) {
        const t = v.context.token,
          items = [];
        const item = (glyph, label, run, disabled = false, danger = false, dress) =>
          items.push({
            icon: glyph,
            label,
            run: () => {
              controller.call("closeContext");
              return run();
            },
            disabled,
            danger,
            dress,
          });
        if (v.selection.length === 1 && t.canOpenSheet)
          item("BookOpenText", "Open character sheet", () =>
            controller.call("openSheet", t),
          );
        if (v.selection.length === 1 && t.canControl)
          item('SlidersHorizontal', text('Quick controls'), () => quick.open(t.id));
        if (gm) {
          const selectedIds = v.selection.map(token => token.id);
          item('Sword', text('Add to initiative'), async () => {
            const {gravewright} = await import('/static/gravewright_modules/frontend-api.js');
            let encounter = await gravewright.combat.state({sceneId: map.id});
            for (const tokenId of new Set(selectedIds)) {
              if (encounter.combatants.some(entry => entry.token_id === tokenId)) continue;
              encounter = await gravewright.combat.add({sceneId: map.id, tokenId, version: encounter.version});
            }
          }, v.busy);
          const marked = v.selection.every(token => token.deathMarker);
          item(marked ? 'ArrowCounterClockwise' : 'Skull', text(marked ? 'Remove death marker' : 'Mark as dead'), async () => {
            const {gravewright} = await import('/static/gravewright_modules/frontend-api.js');
            // Already marked tokens keep the mark a module or the GM gave them.
            const ids = marked ? selectedIds : v.selection.filter(token => !token.deathMarker).map(token => token.id);
            try { await gravewright.tokens.deathMarker[marked ? 'clear' : 'set'](ids); }
            catch { setStatus('Could not change the death marker.', true); }
          }, v.busy);
          if (v.selection.length === 1)
            item('UsersThree', 'Permissions', () => openPermissions('tokens', t.id));
          item(
            t.hidden ? "Eye" : "EyeSlash",
            text(t.hidden ? 'Move to game layer' : 'Move to GM layer'),
            () => controller.call("command", "hidden", { hidden: !t.hidden }),
          );
          item("Binoculars", "Vision", () => controller.call("edit", "vision"));
          if (v.selection.length === 1)
            item("Gear", "Configure", () =>
              controller.call("edit", "configure"),
            );
        }
        if (t.canControl) item("Heart", "Conditions", () =>
          controller.call("edit", "conditions"),
        );
        for (const entry of moduleMenu('tokens', { token: t, tokens: v.selection }))
          item(entry.glyph, entry.label, entry.run, entry.disabled, entry.danger, entry.dress);
        if (gm) {
          item("Copy", "Copy", () => controller.call("copy"));
          item(
            "Clipboard",
            "Paste copy",
            () => controller.call("paste"),
            !v.clipboard.length,
          );
          item(
            "Trash",
            "Remove from scene",
            () => controller.call("remove"),
            false,
            true,
          );
        }
        item(
          "ArrowCounterClockwise",
          "Undo movement",
          () => controller.call("history", true),
          !v.undo.length || v.busy,
        );
        item(
          "ArrowClockwise",
          "Redo movement",
          () => controller.call("history", false),
          !v.redo.length || v.busy,
        );
        menu = context(
          {
            clientX: v.context.x,
            clientY: v.context.y,
            preventDefault() {},
            stopPropagation() {},
          },
          items,
          "Token actions",
        );
      }
    }
  }
  function mixedSelection({detail}) {controller.call('select',detail.ids);}
  function mixedPreview({detail}) {selectionPreview=detail;repaint();}
  window.addEventListener('gravewright:mixed-selection',mixedSelection);
  window.addEventListener('gravewright:selection-preview',mixedPreview);
  function paint() {
    const selection = [...controller.view.selected];
    const changed = JSON.stringify(selection) !== JSON.stringify(window.gravewrightTokenSelection);
    window.gravewrightTokenSelection = selection;
    window.gravewrightTokenState = {tokens: rows};
    if (changed) board.cancelTokenFollow?.();
    if (changed) window.dispatchEvent(new CustomEvent('gravewright:token-selection'));
    const v = controller.view,
      p = props(),
      g = grid(),
      view = p.viewport,
      scale = view.scale;
    lastViewport = view;
    quick.update(v.displayed, v.selected, v.interactive && !v.route.length && !selectionPreview, token => ({
      x: view.x + (token.gridX + token.cells) * g.cell * scale,
      y: view.y + token.gridY * g.cell * scale,
    }));
    showLoot(v.displayed, view, g);
    showModules(v.displayed, view, g);
    svg.classList.toggle("token-workspace--pass", !v.interactive);
    svg.classList.toggle("token-workspace--routing", !!v.route.length);
    const group = node("g", {
      transform: `translate(${view.x} ${view.y}) scale(${scale})`,
    });
    const combat = window.gravewrightCombatState;
    const turns = new Map(combat?.active && combat.sceneId === map.id
      ? combat.combatants.filter(entry => entry.token_id).map(entry => [entry.token_id, entry]) : []);
    for (const stored of v.displayed) {
      let t=stored;
      if(selectionPreview?.objects.some(o=>o.key==='token:'+stored.id)){
        const {center,dx,dy,angle}=selectionPreview,a=angle*Math.PI/180;
        const x=g.x+(stored.gridX+stored.cells/2)*g.cell-center.x;
        const y=g.y+(stored.gridY+(stored.heightCells??stored.cells)/2)*g.cell-center.y;
        t={...stored,gridX:(center.x+x*Math.cos(a)-y*Math.sin(a)+dx-g.x)/g.cell-stored.cells/2,
          gridY:(center.y+x*Math.sin(a)+y*Math.cos(a)+dy-g.y)/g.cell-(stored.heightCells??stored.cells)/2,rotation:(stored.rotation||0)+angle};
      }
      const turn = turns.get(t.id);
      if (t.showTurnIndicator !== false && (turn?.is_current || turn?.is_next)) {
        const nextTurn = !turn.is_current;
        const turnClass = nextTurn ? ' token-workspace__turn--next' : '';
        group.append(node('ellipse', {
        class: 'token-workspace__turn-disc' + turnClass,
        [nextTurn ? 'data-combat-next' : 'data-combat-current']: t.id,
        cx: (t.gridX + t.cells / 2) * g.cell,
        cy: (t.gridY + (t.heightCells ?? t.cells) / 2) * g.cell,
        rx: t.cells * g.cell / 2 + 4 / scale,
        ry: (t.heightCells ?? t.cells) * g.cell / 2 + 4 / scale,
        'stroke-width': 2 / scale, 'pointer-events': 'none',
        }));
      }
      const r = node("rect", {
        x: t.gridX * g.cell,
        y: t.gridY * g.cell,
        width: t.cells * g.cell,
        height: (t.heightCells ?? t.cells) * g.cell,
        fill: "transparent",
        role: "button",
        tabindex: 0,
        "aria-label": "Token: " + t.name + (t.deathMarker ? ", " + markerLabel(t.deathMarker, text) : ""),
        "aria-pressed": String(v.selected.includes(t.id)),
      });
      r.onkeydown = (e) => {
        if (e.key === "Enter" && t.canOpenSheet) {
          e.preventDefault();
          e.stopPropagation();
          controller.call("openSheet", t);
        }
      };
      group.append(r);
      if (conditionLayout() === 'classic') {
        const conditions = t.conditions || [], size = t.cells * g.cell;
        const badgeSize = Math.max(13, Math.min(21, size / 3));
        const columns = Math.max(1, Math.floor(size / (badgeSize + 2)));
        const target = (label, x, y, width, height) => {
          const hit = node('rect', { x, y, width, height, fill: 'transparent',
            tabindex: 0, role: 'img', 'aria-label': label,
            'aria-describedby': conditionTip.id, 'data-condition-label': label });
          group.append(hit);
        };
        conditions.slice(0, 8).forEach((condition, index) => target(conditionTooltip(condition),
          t.gridX * g.cell + (index % columns) * (badgeSize + 2),
          t.gridY * g.cell - badgeSize - 3 - Math.floor(index / columns) * (badgeSize + 2),
          badgeSize, badgeSize));
        if (conditions.length > 8) target(conditions.slice(8).map(conditionTooltip).join('\n\n'),
          t.gridX * g.cell + size + 3, t.gridY * g.cell - 13, 32, 16);
      }
    }
    for (const t of v.destinations)
      group.append(
        node(isHex(map.gridType) ? "polygon" : "rect", {
          class: "token-workspace__destination",
          ...(isHex(map.gridType) ? {
            points: hexOutline(map.gridType, hexesUnder(map.gridType, t.cells, { x: t.gridX, y: t.gridY }))
              .map(point => `${point.x * g.cell},${point.y * g.cell}`).join(" "),
          } : {
            x: t.gridX * g.cell,
            y: t.gridY * g.cell,
            width: t.cells * g.cell,
            height: (t.heightCells ?? t.cells) * g.cell,
          }),
          fill: "#c09a5a0d",
          stroke: "#c09a5a",
          "stroke-width": 1 / scale,
          "stroke-dasharray": `${5 / scale} ${3 / scale}`,
          "pointer-events": "none",
        }),
      );
    const distance = (n) =>
      `${translator.number(n, {maximumFractionDigits: 2})} ${!map.measureUnit || map.measureUnit === "units" ? text("units") : map.measureUnit}`;
    if (v.route.length) {
      const route = node("g", {
        class: "token-workspace__route",
        "pointer-events": "none",
      });
      route.append(
        node("polyline", {
          points: v.routeLine,
          fill: "none",
          stroke: "#e9c46a",
          "stroke-width": 2 / scale,
        }),
      );
      if (v.suggestedLine)
        route.append(
          node("polyline", {
            points: v.suggestedLine,
            class: "token-workspace__suggested",
            fill: "none",
            stroke: "#7bdcb5",
            "stroke-width": 2 / scale,
            "stroke-dasharray": `${8 / scale} ${5 / scale}`,
          }),
        );
      for (const s of v.routeMeasurement.segments)
        route.append(
          node(
            "text",
            {
              class: "token-workspace__route-distance",
              x: s.x * g.cell,
              y: s.y * g.cell - 13 / scale,
              "font-size": 13 / scale,
              "stroke-width": 5 / scale,
              "text-anchor": "middle",
            },
            distance(s.distance),
          ),
        );
      v.route.slice(1).forEach((step, i) => {
        const t = step[0],
          point = node("g", {
            transform: `translate(${(t.gridX + t.cells / 2) * g.cell} ${(t.gridY + (t.heightCells ?? t.cells) / 2) * g.cell})`,
          });
        point.append(
          node("circle", {
            r: 10 / scale,
            fill: "#171d23",
            stroke: "#e9c46a",
            "stroke-width": 1 / scale,
          }),
          node(
            "text",
            {
              fill: "#e9c46a",
              "text-anchor": "middle",
              "dominant-baseline": "central",
              "font-size": 11 / scale,
            },
            i + 1,
          ),
        );
        route.append(point);
      });
      const t = v.routeEnd;
      if (t) {
        const summary = node("g", {
          transform: `translate(${(t.gridX + t.cells / 2) * g.cell} ${(t.gridY + (t.heightCells ?? t.cells) / 2) * g.cell}) scale(${1 / scale})`,
        });
        summary.append(
          node(
            "text",
            {
              x: 21,
              y: -13,
              class: "token-workspace__route-distance",
              "font-size": 13,
              "stroke-width": 5,
            },
            text("Your route: {distance}", {distance: distance(v.routeMeasurement.total)}),
          ),
        );
        if (v.suggestedMeasurement) {
          summary.append(
            node(
              "text",
              {
                x: 21,
                y: 8,
                class:
                  "token-workspace__route-distance token-workspace__route-distance--suggested",
                "font-size": 13,
                "stroke-width": 5,
              },
              text("Suggested: {distance}", {distance: distance(v.suggestedMeasurement.total)}),
            ),
            node(
              "text",
              {
                x: 21,
                y: 29,
                class:
                  "token-workspace__route-distance token-workspace__route-distance--suggested",
                "font-size": 11,
                "stroke-width": 5,
              },
              v.routeMeasurement.total > v.suggestedMeasurement.total
                ? text("Save {distance}", {distance: distance(v.routeMeasurement.total - v.suggestedMeasurement.total)})
                : text("Route avoids walls"),
            ),
          );
          const foreign = node("foreignObject", {
              x: 21,
              y: 37,
              width: 200,
              height: 34,
              class: "token-workspace__route-action",
            }),
            button = document.createElement("button");
          button.className = "token-workspace__use-route";
          button.textContent = text("Use suggested route");
          button.onpointerdown = (e) => {
            e.preventDefault();
            e.stopPropagation();
          };
          button.onclick = (e) => {
            e.stopPropagation();
            controller.call("useSuggestedRoute");
          };
          foreign.append(button);
          summary.append(foreign);
        }
        route.append(summary);
      }
      group.append(route);
    }
    if (v.marquee) {
      const a = v.marquee.from,
        b = v.marquee.to;
      group.append(
        node("rect", {
          x: Math.min(a.x, b.x),
          y: Math.min(a.y, b.y),
          width: Math.abs(a.x - b.x),
          height: Math.abs(a.y - b.y),
          fill: "#c09a5a22",
          stroke: "#c09a5a",
          "stroke-width": 1 / scale,
        }),
      );
    }
    const fragment = document.createDocumentFragment();
    fragment.append(group);
    patchSVG(svg, fragment);
    if (activeBadge && (!activeBadge.isConnected || !activeBadge.hasAttribute('data-condition-label'))) hideConditionTip();
    else if (activeBadge) conditionTip.textContent = activeBadge.dataset.conditionLabel;
    setStatus(v.error || "", !!v.error);
    const pieces = v.displayed.map((t) => ({
      key: t.id,
      teleportVersion: t.teleportVersion,
      x: g.x + (t.gridX + t.cells / 2) * g.cell,
      y: g.y + (t.gridY + (t.heightCells ?? t.cells) / 2) * g.cell,
      size: t.cells * g.cell,
      height: (t.heightCells ?? t.cells) * g.cell,
      label: t.name,
      imageUrl: t.imageUrl,
      accent:
        {
          friendly: "#79c39a",
          hostile: "#e17b7b",
          neutral: "#c09a5a",
          unknown: "#a9a193",
        }[t.disposition] || "#c09a5a",
      rotation: t.rotation,
      hidden: t.hidden,
      crossLevel: t.crossLevel === true,
      selected: v.selected.includes(t.id),
      hovered: hover === t.id,
      nameDisplay: t.nameDisplay,
      bars: t.bars,
      conditions: conditionLayout() === 'classic' ? t.conditions : [],
      ...(t.deathMarker ? { deathMarker: { icon: t.deathMarker.iconUrl, scale: t.deathMarker.scale,
        grayscale: t.deathMarker.grayscale, label: markerLabel(t.deathMarker, text),
        ...markerArt(t.deathMarker, repaint) } } : {}),
    }));
    const preview =
      gm &&
      v.interactive &&
      v.selected.length > 0 &&
      state.lighting.mode === "dynamic";
    const vision = v.displayed
      .filter(
        (t) =>
          !t.crossLevel &&
          t.visionEnabled !== false &&
          (gm || !t.hidden) &&
          (preview ? v.selected.includes(t.id) : !gm && t.canControl),
      )
      .map((t) => ({
        sourceId: t.id,
        x: g.x + (t.gridX + t.cells / 2) * g.cell,
        y: g.y + (t.gridY + (t.heightCells ?? t.cells) / 2) * g.cell,
        radius: (t.visionRange || 0) * g.cell,
        elevation: (t.elevation || 0) + (t.observerHeight || 0),
      }));
    const presentation = {
      pieces,
      tokenPresentation: {
        vision: gm && !preview ? state.vision : vision,
        previewTokenVision: preview,
      },
    };
    const key = JSON.stringify(presentation);
    if (key !== lastRender) {
      lastRender = key;
      board.update(presentation);
      window.dispatchEvent(new CustomEvent('gravewright:token-vision', {
        detail: { sceneId: map.id, vision: presentation.tokenPresentation.vision },
      }));
    }
    const follow = camera.update({...v, interactive: v.interactive && !selectionPreview}, g, gm);
    if (follow) board.followToken?.(follow);
    else if (!v.interactive || selectionPreview) board.cancelTokenFollow?.();
    dialog(v);
  }
  const motion = (e) => controller.receiveMotion(e.detail),
    snapshot = (e) => {
      if (closed || e.detail.mapId !== map.id) return;
      // Revoked scene access sends an empty reset without disclosing a floor.
      if (Object.hasOwn(e.detail, 'levelId')) {
        if ((e.detail.levelId ?? null) !== (map.levelId ?? null)) return;
      } else if (e.detail.tokens?.length !== 0) return;
      readRevision++;
      rows = teleports.apply(snapshots.accept(e.detail.tokens), e.detail.teleports);
      controller.update({ tokens: rows });
    },
    layers = (e) => {
      if (closed || e.detail.sceneId !== map.id || (e.detail.levelId ?? null) !== (map.levelId ?? null)) return;
      state = e.detail;
      controller.update(props());
    },
    viewport = () => {
      hideConditionTip();
      const previous = lastViewport, next = props().viewport;
      lastViewport = next;
      const g = grid(), v = controller.view;
      quick.update(v.displayed, v.selected, v.interactive && !v.route.length && !selectionPreview, token => ({
        x: next.x + (token.gridX + token.cells) * g.cell * next.scale,
        y: next.y + token.gridY * g.cell * next.scale,
      }));
      showLoot(v.displayed, next, g);
      showModules(v.displayed, next, g);
      controller.update({ viewport: next }, false);
      // Panning only translates the existing world-coordinate hit targets.
      if (previous?.scale === next.scale && svg.firstElementChild)
        svg.firstElementChild.setAttribute('transform', `translate(${next.x} ${next.y}) scale(${next.scale})`);
      else repaint();
    };
  const focusToken=({detail})=>{
    const token=rows.find(row=>row.id===detail.id);if(!token)return;
    const g=grid();board.ping({x:g.x+(token.gridX+token.cells/2)*g.cell,y:g.y+(token.gridY+(token.heightCells||token.cells)/2)*g.cell},true);
  };
  const openTokenSheet=({detail})=>{const token=rows.find(row=>row.id===detail.id);if(token?.canOpenSheet)controller.call('openSheet',token);};
  window.addEventListener('gravewright:focus-token',focusToken);
  window.addEventListener('gravewright:open-token-sheet',openTokenSheet);
  window.addEventListener("gravewright:token.drag", motion);
  window.addEventListener("gravewright:tokens.state", snapshot);
  window.addEventListener("gravewright:map-layers", layers);
  window.addEventListener("gravewright:map-viewport", viewport);
  const observer = new MutationObserver(() =>
    controller.update({ tool: props().tool, layer: props().layer }),
  );
  observer.observe(document.getElementById("table-workspace"), {
    attributes: true,
    attributeFilter: ["data-table-layer"],
  });
  const click = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      if (!closed) controller.update({ tool: props().tool });
    });
  };
  window.addEventListener("click", click);
  function dragover(e) {
    if (
      gm &&
      e.dataTransfer.types.includes("application/x-gravewright-actor")
    ) {
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
    }
  }
  /** The server centers the token on a hexagonal grid: it knows the size on the sheet. */
  function dropPlace(clientX, clientY) {
    const point = board.worldAt({ x: clientX, y: clientY }), g = grid(), hex = map.gridVisible && isHex(map.gridType);
    const snap = (v) => Math.max(0, map.gridVisible && !hex ? Math.round(v) : v);
    return { gridX: snap((point.x - g.x) / g.cell), gridY: snap((point.y - g.y) / g.cell), ...(hex ? { snap: true } : {}) };
  }
  async function drop(e) {
    const raw = e.dataTransfer.getData("application/x-gravewright-actor");
    if (!gm || !raw) return;
    e.preventDefault();
    e.stopPropagation();
    try {
      const a = JSON.parse(raw);
      if (!a.actorId) return;
      await command("place", { actorId: a.actorId, ...dropPlace(e.clientX, e.clientY) });
    } catch (error) {
      setStatus(error.message, true);
    }
  }
  const stopForeign = onForeignDrop((event) => {
    if (
      !gm ||
      event.subject.kind !== "actor" ||
      event.subject.folder ||
      event.surface !== "board"
    )
      return;
    command("place", { actorId: event.subject.id, ...dropPlace(event.x, event.y) }).catch((error) => {
      setStatus(error.message, true);
    });
  });
  surface.addEventListener("dragover", dragover);
  surface.addEventListener("drop", drop);
  window.gravewrightRealtime.tokensSubscribe(map.id);
  read().catch((e) => {
    setStatus(e.message, true);
  });
  return {
    setMap(next) {
      map = next;
      controller.update(props());
    },
    update(next) {
      state = next;
      controller.update(props());
    },
    destroy() {
      if (closed) return;
      closed = true;
      board.cancelTokenFollow?.();
      teleports.clear();
      snapshots.clear();
      quick.destroy();
      loot.destroy();
      tokensDrawn({ sceneId: map.id, rows: [] });
      window.removeEventListener('storage', conditionsChanged);
      window.removeEventListener('gravewright:combat-state', combatChanged);
      window.removeEventListener('gravewright:condition-layout', conditionsChanged);
      window.removeEventListener('gravewright:mixed-selection',mixedSelection);
      window.removeEventListener('gravewright:selection-preview',mixedPreview);
      stopForeign();
      cancelAnimationFrame(frame);
      controller.destroy();
      observer.disconnect();
      window.gravewrightRealtime.tokensSubscribe(null);
      for (const [name, fn] of [
        ["gravewright:focus-token", focusToken],
        ["gravewright:open-token-sheet", openTokenSheet],
        ["gravewright:token.drag", motion],
        ["gravewright:tokens.state", snapshot],
        ["gravewright:tokens.sight", sightStatus],
        ["gravewright:map-layers", layers],
        ["gravewright:map-viewport", viewport],
        ["click", click],
      ])
        window.removeEventListener(name, fn);
      surface.removeEventListener("dragover", dragover);
      surface.removeEventListener("drop", drop);
      svg.remove();
      conditionTip.remove();
      status.remove();
      sightNotice.remove();
      editor?.remove();
      confirmation?.close(true);
      menu?.remove();
      sheet?.close();
      window.gravewrightTokenSelection = [];
      window.gravewrightTokenState = { tokens: [] };
      window.dispatchEvent(new CustomEvent('gravewright:token-selection'));
    },
  };
}
