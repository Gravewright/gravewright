import { activationMessage, activeSystemPackage, tablePackages } from "./table-packages.js";
import { HttpClient } from "./http-client.js";
import { BrowserBridge } from "./browser-bridge.js";
import { ModuleRuntime } from "./module-runtime.js";
import { rollResultContext, setRollResultVisible } from "./roll-results.js";
import { attachSurface } from "./frontend-api.js";
import { contentReady, afterContentReady } from '/static/gravewright_table/content-state.js';
import { createTranslator } from "./i18n.js";
import { tokenConditionsContext } from '/static/gravewright_tokens/conditions-surface.js';
// Table integration: native DOM surfaces are attached to both host-page UI
// registrations and signed-package mounts, each with its own lifetime ownership.
const table = document.querySelector("#table-workspace");
if (table) {
  const translator = createTranslator();
  let render = function(moduleState = state) {
    if (!pane) return;
    pane.classList.add("module-marketplace");
    pane.replaceChildren();
    const header = document.createElement("header");
    header.className = "module-marketplace__header";
    const title = document.createElement("h3");
    title.textContent = translator.t("Installed extensions");
    header.append(title);
    if (manage) {
      const browse = document.createElement("a");
      browse.href = "/inside?section=marketplace";
      browse.textContent = translator.t("Marketplace");
      browse.target = "_blank";
      browse.rel = "noopener";
      header.append(browse);
    }
    pane.append(header);
    const error = document.createElement("p");
    error.className = "module-marketplace__error";
    error.role = "alert";
    // An activation failure stays visible until the GM changes the selection again.
    error.textContent = activationError;
    error.hidden = !activationError;
    pane.append(error);
    const customizeButton = (id, onError = report) => {
      const customize = document.createElement("button");
      customize.type = "button";
      customize.dataset.moduleCustomize = id;
      customize.textContent = translator.t("Customize");
      customize.onclick = async () => {
        customize.disabled = true;
        try { await runtime.customize(id); } catch (error) { onError(error); }
        finally { customize.disabled = scope.signal.aborted || !runtime.canCustomize(id); }
      };
      return customize;
    };
    if (systemCustomization) {
      systemCustomization.replaceChildren();
      const pkg = activeSystemPackage(packages, table.dataset.systemId, moduleState?.modules);
      systemCustomization.hidden = !pkg || !runtime.canCustomize(pkg.id);
      if (!systemCustomization.hidden) {
        const error = document.createElement('p');
        error.role = 'alert';
        error.hidden = true;
        const customize = customizeButton(pkg.id, failure => {
          error.textContent = translator.t('A module could not load correctly. Refresh to retry.');
          error.hidden = false;
          report(failure);
        });
        systemCustomization.append(customize, error);
      }
    }
    const visiblePackages = tablePackages(packages, table.dataset.systemId, moduleState?.modules);
    if (!visiblePackages.length) {
      const p = document.createElement("p");
      p.textContent = translator.t("No extensions installed.");
      pane.append(p);
    }
    const list = document.createElement('ul');
    list.className = 'module-marketplace__list';
    pane.append(list);
    for (const pkg of visiblePackages) {
      const row = document.createElement("li");
      row.className = "module-marketplace__item";
      row.dataset.packageId = pkg.id;
      row.dataset.packageVersion = pkg.version;
      const strong = document.createElement("strong"), actions = document.createElement('div');
      actions.className = 'module-marketplace__actions';
      strong.textContent = pkg.name;
      row.append(strong, actions);
      const active = moduleState?.modules.some((m) => m.id === pkg.id && m.version === pkg.version);
      if (!pkg.revoked && active && runtime.canCustomize(pkg.id)) actions.append(customizeButton(pkg.id));
      if (pkg.revoked) {
        const span = document.createElement("span");
        span.textContent = translator.t("Revoked");
        actions.append(span);
      } else if (manage) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = translator.t(active ? "Deactivate" : "Activate");
        b.onclick = async () => {
          b.disabled = true;
          const modules = Object.fromEntries(moduleState.modules.map((m) => [m.id, m.version]));
          if (active) delete modules[pkg.id];
          else modules[pkg.id] = pkg.version;
          await configure(modules, Object.fromEntries(Object.entries(moduleState.replacements).filter(([, id]) => modules[id])), moduleState.moduleSetRevision);
          // The table's language is chosen when the page loads.
          if (pkg.locales && !activationError) location.reload();
        };
        actions.append(b);
      }
      list.append(row);
    }
  }, attach = function(element, domain, context = {}, viewport) {
    if (surfaces.has(element)) return;
    const root = document.createElement("div");
    root.className = "gw-module-surface";
    root.dataset.domain = domain;
    element.append(root);
    const native = [...element.children].filter((e) => e !== root);
    let hidden, suppressed = false;
    const release = runtime.attach({ domain, root, viewport, context: { tableId, mountId: "", moduleSetRevision: "0", ...context }, defaultVisible: async (visible) => {
      if (domain === 'dice.result' && setRollResultVisible(element, root, visible)) return;
      if (element.setDefaultVisible) await element.setDefaultVisible(visible);
      else if (!visible && !suppressed) {
        hidden = native.map(el => el.hidden);
        suppressed = true;
        native.forEach(el => el.hidden = true);
      } else if (visible && suppressed) {
        native.forEach((el, i) => el.hidden = hidden[i]);
        suppressed = false;
      }
    } });
    const releasePublic = attachSurface(element, domain, { tableId, ...context });
    surfaces.set(element, () => {
      element.removeEventListener('gravewright:surface-close', closeSurface);
      releasePublic();
      release();
      root.remove();
      if (domain === 'dice.result') setRollResultVisible(element, root, true);
      if (suppressed) native.forEach((el, i) => el.hidden = hidden[i]);
    });
    function closeSurface() { surfaces.get(element)?.(); surfaces.delete(element); }
    element.addEventListener('gravewright:surface-close', closeSurface, { once: true });
  }, scan = function() {
    document.querySelectorAll('[data-token-conditions-surface]').forEach(element => {
      const context = tokenConditionsContext(element);
      if (context && context.sceneId === window.gravewrightMaps?.current?.id) attach(element, 'token.conditions', { ...context, role: table.dataset.role || 'player' });
    });
    const travel = document.querySelector('[data-travel-surface]');
    if (travel && travel.dataset.sceneId === window.gravewrightMaps?.current?.id) attach(travel, 'scene.travel', { sceneId: travel.dataset.sceneId,
      role: table.dataset.role || 'player', systemId: table.dataset.systemId || '', canManage: travel.dataset.canManage === 'true' });
    document.querySelectorAll(".item-sheet[data-item-id]").forEach(el=>attach(el,"item.sheet",{itemId:el.dataset.itemId,...el.dataset.presentationTicket?{presentationTicket:el.dataset.presentationTicket}:{}}));
    const combat=document.querySelector("#combat-panel .game-directory");
    if(combat){
      const sceneId=window.gravewrightMaps?.current?.id;
      if(combat.dataset.sceneId!==sceneId){surfaces.get(combat)?.();surfaces.delete(combat);combat.dataset.sceneId=sceneId||'';}
      if(sceneId)attach(combat,"combat.tracker",sceneContext());
    }
    document.querySelectorAll("[data-journal-id][data-journal-type]").forEach((el) => attach(el, "journal.sheet", { journalId: el.dataset.journalId }));
    for (const [element, release] of surfaces) if (!element.isConnected || element.dataset.sceneId && element.dataset.sceneId !== window.gravewrightMaps?.current?.id) {
      release();
      surfaces.delete(element);
    }
    for (const element of document.querySelectorAll('#chat-log [data-roll-result]')) {
      if (surfaces.has(element)) continue;
      const context = rollResultContext(element);
      if (context) attach(element, 'dice.result', context);
    }
    for (const [selector, domain] of [["#items-panel .game-directory", "item.directory"], ["#actors-panel .game-directory", "actor.directory"], ["#maps-panel .game-directory", "scene.directory"], ["#chat-panel", "chat.log"], ["[data-table-preferences]", "preferences"], ["#table-workspace", "table.interface"]]) {
      // Campaign preparation mounts document providers, without mounting a live table interface.
      if (domain === 'table.interface' && table.dataset.management === 'true') continue;
      const el = document.querySelector(selector);
      if (el) attach(el, domain);
    }
    document.querySelectorAll(".actor-directory__sheet[data-actor-id],.token-sheet[data-actor-id]").forEach((el) => {
      if (el.dataset.sceneId && el.dataset.sceneId !== window.gravewrightMaps?.current?.id) return;
      attach(el.querySelector('.actor-sheet__content') ?? el, el.classList.contains("token-sheet") ? "token.sheet" : "actor.sheet", { actorId: el.dataset.actorId, systemId: el.dataset.systemId, actorType: el.dataset.actorType, canEdit: el.dataset.canEdit === "true", ...el.dataset.tokenId ? { tokenId: el.dataset.tokenId } : {}, ...el.dataset.sceneId ? sceneContext() : {}, ...el.dataset.presentationTicket?{presentationTicket:el.dataset.presentationTicket}:{} });
    });
  }, sceneContext = function() {
    const map = window.gravewrightMaps?.current;
    if (!map) return {};
    const scale = map.imageScale ?? 1;
    return { sceneId: map.id, width: map.width * scale, height: map.height * scale, grid: { type: map.gridType || "square", size: map.gridSize * scale, distance: map.measureValue, unit: map.measureUnit || "m", offsetX: (map.gridOffsetX || 0) * scale, offsetY: (map.gridOffsetY || 0) * scale } };
  }, scene = function() {
    const map = window.gravewrightMaps?.current, board = window.gravewrightMaps?.board, surface = document.querySelector(".game-board__surface");
    const key = JSON.stringify(sceneContext());
    if (!map || !board || !surface) return;
    if (key === sceneKey && overlay?.isConnected) return;
    sceneKey = key;
    for (const el of [overlay, controls]) {
      surfaces.get(el)?.();
      surfaces.delete(el);
      el?.remove();
    }
    overlay = document.createElement("div");
    overlay.className = "gw-module-overlay";
    surface.append(overlay);
    const view = () => board.viewport();
    attach(overlay, "scene.overlay", sceneContext(), { sceneToViewport: (p) => ({ x: p.x * view().scale + view().x, y: p.y * view().scale + view().y }), viewportToScene: (p) => ({ x: (p.x - view().x) / view().scale, y: (p.y - view().y) / view().scale }) });
    controls = document.createElement("div");
    controls.className = "gw-module-scene-controls";
    surface.append(controls);
    attach(controls, "scene.controls", sceneContext());
  };
  const tableId = table.dataset.tableId, scope = new AbortController(), http = new HttpClient(void 0, () => scope.signal), bridge = new BrowserBridge(tableId);
  const pane = document.querySelector("[data-table-modules]"), manage = pane?.dataset.manage === "true";
  const systemCustomization = document.querySelector('[data-system-customization]');
  let state, packages = [], timer, fetching = false, again = false, activationError = "";
  // The revision being started, and whether an event closed what was running or starting.
  let starting, invalidated = false;
  /** The page is rendered with one release of the table's system; an update replaces it. */
  function showSystemRelease({ modules }) {
    const pkg = activeSystemPackage(packages, table.dataset.systemId, modules);
    if (!pkg) return;
    for (const [selector, value] of [['[data-table-system-name]', pkg.name], ['[data-table-system-version]', pkg.version]]) {
      const shown = document.querySelector(selector);
      if (shown && shown.textContent !== value) shown.textContent = value;
    }
  }
  const report = (error) => {
    if (error?.code === "stale_context" || scope.signal.aborted) return;
    if (error?.status === 401 || error?.code === "authentication_required") {
      scope.abort();
      clearTimeout(timer);
      void runtime.close();
      if (pane) {
        const message = pane.querySelector('[role="alert"]') ?? document.createElement("p");
        message.role = "alert";
        message.className = "module-marketplace__error";
        message.hidden = false;
        const login = document.createElement("a");
        login.href = "/login";
        login.textContent = translator.t("Sign in again");
        message.replaceChildren(document.createTextNode(translator.t("Your session is no longer valid. Sign in again to load table modules. ")), login);
        if (!message.isConnected) pane.append(message);
        for (const button of pane.querySelectorAll("button")) button.disabled = true;
      }
      return;
    }
    const p = pane?.querySelector("[role=alert]");
    if (p) {
      p.textContent = translator.t("A module could not load correctly. Refresh to retry.");
      p.hidden = false;
    }
    console.error("Module recovery required", error);
  };
  const runtime = new ModuleRuntime(bridge, report);
  async function refresh(force = false) {
    if (!contentReady()) return;
    if (scope.signal.aborted) return;
    if (fetching) {
      again = true;
      return;
    }
    fetching = true;
    try {
      const next = await http.get(`/api/tables/${tableId}/modules`, { cache: "no-store" });
      if (scope.signal.aborted) return;
      packages = await http.get("/api/module-packages");
      if (scope.signal.aborted) return;
      // Keep package controls available even when a package fails to start.
      render(next);
      showSystemRelease(next);
      if (force || invalidated || next.moduleSetRevision !== state?.moduleSetRevision) {
        invalidated = false;
        starting = next.moduleSetRevision;
        try { await runtime.reconcile(next); } finally { starting = undefined; }
        state = next;
      }
      render();
    } catch (error) {
      report(error);
    } finally {
      fetching = false;
      clearTimeout(timer);
      if (!scope.signal.aborted) timer = setTimeout(() => refresh(), again ? 0 : 15e3);
      again = false;
    }
  }
  async function configure(modules, replacements, expectedRevision) {
    activationError = "";
    try {
      await http.post(`/api/tables/${tableId}/modules`, { modules, replacements, expectedRevision });
      await refresh();
    } catch (error) {
      if (error?.code === "authentication_required" || error?.status === 401) report(error);
      else activationError = activationMessage(error);
      await refresh();
    }
  }
  const surfaces = /* @__PURE__ */ new Map();
  let sceneKey = "", overlay, controls;
  window.addEventListener("gravewright:module-scene", scene, { signal: scope.signal });
  window.addEventListener("gravewright:map-viewport", (event) => {
    const map = window.gravewrightMaps?.current;
    if (map) bridge.publish("scene.viewport.changed", { tableId, sceneId: map.id, ...event.detail, width: overlay?.clientWidth ?? 0, height: overlay?.clientHeight ?? 0 });
  }, { signal: scope.signal });
  const originalScan = scan;
  const observer = new MutationObserver(() => {
    originalScan();
    scene();
  });
  observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-actor-id"] });
  scan();
  window.addEventListener("gravewright:modules.updated", (event) => {
    // One update may be announced more than once: a repeat must not close the release it started.
    if (![state?.moduleSetRevision, starting].includes(event.detail.moduleSetRevision)) {
      invalidated = true;
      runtime.invalidate();
    }
    void refresh();
  }, { signal: scope.signal });
  window.addEventListener("gravewright:connected", () => refresh(), { signal: scope.signal });
  window.addEventListener("gravewright:access-revoked", () => {
    scope.abort();
    clearTimeout(timer);
    observer.disconnect();
    for (const release of surfaces.values()) release();
    surfaces.clear();
    runtime.invalidate();
    void runtime.close();
  }, { signal: scope.signal });
  let actorIds = /* @__PURE__ */ new Set();
  // Compatibility SDK events are inferred from visible snapshots. A visibility
  // change or reconnect is not proof that a database actor was created/deleted.
  window.addEventListener("gravewright:actors.state", (event) => {
    const next = new Set(event.detail.actors.map((a) => a.id));
    for (const row of event.detail.actors) bridge.publish(actorIds.has(row.id) ? "actor.updated" : "actor.created", { tableId, id: row.id });
    for (const id of actorIds) if (!next.has(id)) bridge.publish("actor.deleted", { tableId, id });
    actorIds = next;
  }, { signal: scope.signal });
  const stopLanguage = translator.onChange(() => render());
  window.addEventListener("pagehide", () => {
    stopLanguage();
    scope.abort();
    clearTimeout(timer);
    observer.disconnect();
    for (const release of surfaces.values()) release();
    void runtime.close();
  }, { once: true });
  afterContentReady(() => void refresh());
}
