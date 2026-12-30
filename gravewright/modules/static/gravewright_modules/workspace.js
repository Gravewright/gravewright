import { activationMessage, activeSystemPackage, tablePackages } from './table-packages.js';
import { HttpClient } from './http-client.js';
import { ModuleBridge } from './browser-bridge.js';
import { ModuleRuntime } from './module-runtime.js';
import { createModuleApi } from './module-api.js';
import { Areas } from './areas.js';
import { LiveStore } from './live.js';
import { MapArea } from './map-area.js';
import { MapRenderer } from './renderer.js';
import { Sheet } from './sheets.js';
import { Toolbar } from './toolbar.js';
import { Lifetime, ModuleError } from './lifetime.js';
import { createTranslator } from './i18n.js';
import { provideMenu, readLive, readMessages, provideShortcut } from './table-hooks.js';
import { contentReady, afterContentReady } from '/static/gravewright_table/content-state.js';
import { tokenConditionsContext } from '/static/gravewright_tokens/conditions-surface.js';
import { renderingPreferences } from '/static/gravewright_maps/render-profile.js';
import { getPath, mergePatch } from '/static/gravewright_web/vendor/datastar-1.0.3.js';

// Connects the parts of the table page to the module engine: it finds the windows and
// panels on the page, runs this table's modules and lists them in Settings.
const table = document.querySelector('#table-workspace');
// The frame rates of the board's own effects in each graphics profile.
const FRAME_RATES = { performance: 15, balanced: 30, quality: 60 };
if (table) mountModules(table);

function mountModules(table) {
  const { tableId, systemId } = table.dataset, role = table.dataset.role || 'player';
  // Campaign preparation opens documents without a live table.
  const live = table.dataset.management !== 'true';
  const translator = createTranslator(), t = translator.t;
  const scope = new AbortController(), { signal } = scope, http = new HttpClient(undefined, () => signal);
  const current = () => window.gravewrightMaps?.current;
  const report = (error, module) => {
    if (signal.aborted || ['stale_context', 'cancelled'].includes(error?.code)) return;
    console.error(module ? `Module ${module.id ?? module}:` : 'Modules:', error);
  };

  let state, packages = [];
  const names = id => packages.find(row => row.id === id)?.name ?? id;
  const areas = new Areas({ role, report, chosen: area => state?.replacements[area], shared: { shortcut: provideShortcut } });
  const store = new LiveStore({ report });
  const map = new MapArea({ table, translate: t, scene: sceneContext });
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  const renderer = new MapRenderer({ map, calm: () => calm.matches, fps: () => FRAME_RATES[renderingPreferences.current().name] ?? 30 });
  calm.addEventListener('change', renderer.preferencesChanged, { signal });
  const toolbar = new Toolbar({ table, role });
  const bridge = new ModuleBridge(tableId, () => runtime.revision, { http, scene: () => current()?.id });
  const runtime = new ModuleRuntime({
    report, changed: () => { if (!signal.aborted) render(); },
    create: (descriptor, life) => {
      const { api, module } = createModuleApi({ descriptor: { ...descriptor, name: names(descriptor.id) }, life, bridge, areas, map, renderer, toolbar, store,
        member: { id: table.dataset.profileId, role }, report, shortcut: provideShortcut, table: { scene: sceneContext, open: openArea } });
      return module.api = api;
    },
  });
  const disposers = [readLive(payload => store.receive(payload))];

  /** The open scene, in the pixels api.map uses. */
  function sceneContext() {
    const scene = current();
    if (!scene) return null;
    const scale = scene.imageScale ?? 1;
    return { id: scene.id, levelId: scene.levelId ?? null, name: scene.name, width: scene.width * scale, height: scene.height * scale, grid: {
      type: scene.gridType || 'square', size: scene.gridSize * scale, distance: scene.measureValue, unit: scene.measureUnit || 'm',
      offsetX: (scene.gridOffsetX || 0) * scale, offsetY: (scene.gridOffsetY || 0) * scale } };
  }

  const PANELS = [['#chat-panel', '', 'chat', 'chat'], ['#combat-panel', '.game-directory', 'combat', 'combat'], ['#maps-panel', '.game-directory', 'scenes', 'scenes'],
    ['#actors-panel', '.game-directory', 'actors', 'actors'], ['#items-panel', '.game-directory', 'items', 'items'], ['#compendiums-panel', '.game-directory', 'compendiums', 'compendiums'],
    ['[data-table-preferences]', '', 'settings', 'settings']];
  const shown = element => {
    if (element.ownerDocument !== document) return element.isConnected;
    for (let node = element; node && node !== document.body; node = node.parentElement) if (node.hidden || node.style.display === 'none') return false;
    return element.isConnected;
  };
  /** Opens a panel, or one document of an area. */
  function openArea(area, id) {
    const find = type => window.dispatchEvent(new CustomEvent('gravewright:search-open', { detail: { type, id } }));
    if (area === 'sheet') {
      const [kind, target] = typeof id === 'string' ? ['actor', id] : Object.entries(id ?? {})[0] ?? [];
      if (typeof target !== 'string' || !['actor', 'item', 'token'].includes(kind)) throw new ModuleError('invalid_data', 'api.sheet.open takes an actor id, { token: id } or { item: id }.');
      if (kind === 'token') window.dispatchEvent(new CustomEvent('gravewright:open-token-sheet', { detail: { id: target } }));
      else window.dispatchEvent(new CustomEvent('gravewright:search-open', { detail: { type: kind, id: target } }));
      return;
    }
    if (id !== undefined && ['actors', 'items', 'journals', 'scenes', 'map'].includes(area)) {
      if (typeof id !== 'string') throw new ModuleError('invalid_data', `api.${area}.open takes an id.`);
      find({ actors: 'actor', items: 'item', journals: 'journal', scenes: 'scene', map: 'scene' }[area]);
      return;
    }
    if (area === 'map') throw new ModuleError('invalid_data', 'api.map.open takes a scene id.');
    if (area === 'settings') { mergePatch({ _house: true, _houseSection: 'preferences' }); return; }
    if (area === 'chat') { if (!getPath('_chatOpen')) window.gravewrightRealtime.toggleChat(); return; }
    const panel = document.querySelector({ combat: '#combat-panel', scenes: '#maps-panel', actors: '#actors-panel', items: '#items-panel', journals: '#journals-panel', compendiums: '#compendiums-panel' }[area]);
    if (panel && !shown(panel)) table.querySelector(`[data-dock-entry="panel:${area === 'compendiums' ? 'content' : area}"]`)?.click();
  }

  // Instances: what is open now, by its element.
  const instances = new Map();
  const attach = (element, make) => { if (!instances.has(element)) instances.set(element, areas.attach(Object.assign(make(), { element }))); };
  const release = element => { const instance = instances.get(element); instances.delete(element); if (instance) areas.detach(instance); };

  function sheet(element) {
    const { itemId, actorType, sceneId } = element.dataset, content = element.querySelector('.actor-sheet__content');
    const life = new Lifetime(report), opened = new Sheet({ window: element, life, areas, tableId });
    const instance = { area: 'sheet', element: content ?? element, type: actorType, system: element.dataset.systemId || systemId, readOnly: !!opened.ticket, sceneId, window: element,
      title: () => t('Sheet'), describe: opened.describe, subject: opened.subject, closed: () => opened.close(),
      ready: () => opened.ready().then(() => { instance.type ??= opened.view.type; }),
      cover: on => content ? content.setDefaultVisible?.(!on) : element.setDefaultVisible?.(!on) };
    // An item's window is one form: buttons fit in it, module content goes after it.
    if (itemId) instance.bar = node => { const header = element.querySelector('header'); if (node.classList.contains('gw-area--bar')) (element.querySelector('.gw-area--tabs') ?? header).after(node); else header.after(node); };
    opened.instance = instance;
    return instance;
  }
  const documents = {
    '.actor-directory__sheet[data-actor-id],.token-sheet[data-actor-id],.item-sheet[data-item-id]': element => {
      const key = element.querySelector('.actor-sheet__content') ?? element;
      if (element.dataset.sceneId && element.dataset.sceneId !== current()?.id) return;
      if (!instances.has(key)) attach(key, () => sheet(element));
    },
    '[data-journal-id][data-journal-type]': element => attach(element, () => {
      const journal = { id: element.dataset.journalId, type: element.dataset.journalType };
      return { area: 'journals', type: journal.type, title: () => t('Journal'), describe: () => ({ journal: Object.freeze(journal) }), subject: () => ({ journal }) };
    }),
    '[data-token-conditions-surface]': element => {
      const context = tokenConditionsContext(element);
      if (!context || context.sceneId !== current()?.id || instances.has(element)) return;
      const subject = () => {
        const rows = map.tokens(), token = rows.find(row => row.id === context.tokenId) ?? context.token;
        return structuredClone({ token, tokens: [token] });
      };
      attach(element, () => ({ area: 'tokens', type: context.actorType, sceneId: context.sceneId, describe: () => ({ get token() { return subject().token; } }), subject }));
      element.addEventListener('gravewright:surface-close', () => release(element), { once: true });
    },
    '[data-travel-surface]': element => {
      if (element.dataset.sceneId === current()?.id) attach(element, () => ({ area: 'travel', sceneId: element.dataset.sceneId, system: systemId }));
    },
  };
  const panels = () => PANELS.map(([outer, inner, area]) => {
    const panel = document.querySelector(outer) ?? [...instances].find(([, instance]) => instance.area === area)?.[1].panel;
    return { panel, area, element: panel && (inner ? panel.querySelector(inner) : panel) };
  }).filter(({ element }) => element);

  let surface, sceneKey = '', board;
  /** The scene that opened, closed or changed its size or grid. */
  function scene() {
    const next = document.querySelector('.game-board__surface'), maps = window.gravewrightMaps;
    const key = next && maps?.current && maps.shown === maps.current.id ? JSON.stringify(sceneContext()) : '';
    if (next === surface && key === sceneKey) return;
    surface = next; sceneKey = key;
    if (board) { areas.detach(board); board = undefined; renderer.closeScene(); map.closeScene(); }
    if (!key || !next) return;
    map.open(next);
    renderer.open();
    board = areas.attach({ area: 'map', element: map.controls, describe: module => ({ get scene() { return sceneContext(); }, get root() { return module.api.map.root; } }),
      subject: () => { const view = map.view; return { scene: sceneContext(), point: view && map.toMap({ x: next.clientWidth / 2, y: next.clientHeight / 2 }) }; } });
  }

  function scan() {
    for (const [selector, visit] of Object.entries(documents)) for (const element of document.querySelectorAll(selector)) visit(element);
    if (live) {
      for (const { panel, area, element } of panels()) {
        if (!shown(element)) release(element);
        else attach(element, () => ({ area, panel, system: systemId }));
      }
      scene();
    }
    for (const [element, instance] of instances) {
      const gone = instance.sceneId && instance.sceneId !== current()?.id;
      if (!element.isConnected || gone) release(element); else instance.layout?.repair();
    }
  }
  const observer = new MutationObserver(scan);
  observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-actor-id'] });
  const visibility = new MutationObserver(scan);
  const watched = new Set();
  for (const [selector] of PANELS) for (let node = document.querySelector(selector); node && node !== document.body; node = node.parentElement) watched.add(node);
  for (const node of watched) visibility.observe(node, { attributes: true, attributeFilter: ['style', 'hidden'] });

  /** A roll with the number the chat shows; null when its result is not one number. */
  const withTotal = roll => {
    const total = value => value?.value?.kind === 'number' ? Math.floor(value.value.value) : null;
    return roll ? { ...roll, total: total(roll.result), ...(roll.batch ? { batch: roll.batch.map(row => ({ ...row, total: total(row.result) })) } : {}) } : null;
  };
  // Chat messages are many and small: each is an instance only while it is on the screen.
  const messages = new Map();
  if (live) disposers.push(readMessages({
    shown({ entry, element }, fresh) {
      const message = { id: entry.id, text: entry.text ?? '', author: entry.from, roll: withTotal(entry.roll), visibility: entry.visibility, sceneId: entry.sceneId ?? null, at: entry.at };
      const describe = () => structuredClone({ ...message, card: entry.metadata?.card ?? null });
      const added = [areas.attach({ area: 'message', element, end: true, card: entry.metadata?.card, rolled: fresh && !!entry.roll, describe, subject: view => ({ message: view, roll: view.roll }) })];
      const result = entry.roll && element.querySelector('[data-roll-result]');
      if (result) added.push(areas.attach({ area: 'dice', element: result, end: true, system: systemId, describe, subject: view => ({ message: view, roll: view.roll }) }));
      messages.set(entry.id, { added, element, message });
    },
    hidden({ entry }) { for (const instance of messages.get(entry.id)?.added ?? []) areas.detach(instance); messages.delete(entry.id); },
  }));
  document.getElementById('chat-log')?.addEventListener('contextmenu', event => {
    const article = event.target.closest('[data-message-id]'), found = article && messages.get(article.dataset.messageId);
    if (!found || event.target.closest('a,input,textarea')) return;
    const [chat, dice] = found.added, subject = instance => module => areas.subject(module, instance);
    const entries = [...areas.menu('chat', subject(chat)), ...dice && event.target.closest('[data-roll-result]') ? areas.menu('dice', subject(dice)) : []];
    if (!entries.length) return;
    event.preventDefault();
    const at = { clientX: event.clientX, clientY: event.clientY, preventDefault() {}, stopPropagation() {} };
    void import('/static/gravewright_actors/workspace.js').then(({ context }) => context(at, entries.map(entry => ({ ...entry, icon: entry.glyph })), t('Message actions')));
  }, { signal });

  const tokenSubject = ({ token, tokens }) => structuredClone({ token, tokens });
  disposers.push(provideMenu('tokens', clicked => areas.menu('tokens', () => tokenSubject(clicked))),
    provideMenu('map', clicked => areas.menu('map', () => structuredClone(clicked))));
  areas.selected.set('tokens', module => { const tokens = module.api.tokens.selected; return tokens.length ? { token: tokens[0], tokens } : undefined; });
  areas.selected.set('map', module => board && areas.subject(module, board));
  window.addEventListener('gravewright:map-viewport', ({ detail }) => { map.moved(); if (board) areas.changed(board, detail && { ...detail }); }, { signal });
  window.addEventListener('gravewright:module-scene', scan, { signal });

  // The table's modules, and their list in Settings.
  const pane = document.querySelector('[data-table-modules]'), manage = pane?.dataset.manage === 'true';
  let timer, fetching = false, again = false, activationError = '';
  function failed(error) {
    if (error?.code === 'stale_context' || signal.aborted) return;
    if (error?.status !== 401 && error?.code !== 'authentication_required') {
      report(error);
      if (!activationError) { activationError = t('Could not read the table modules.'); render(); activationError = ''; }
      return;
    }
    close();
    if (!pane) return;
    const message = pane.querySelector('[role="alert"]') ?? node('p', '');
    message.role = 'alert'; message.className = 'module-marketplace__error'; message.hidden = false;
    const login = node('a', t('Sign in again')); login.href = '/login';
    message.replaceChildren(document.createTextNode(t('Your session is no longer valid. Sign in again to load table modules. ')), login);
    if (!message.isConnected) pane.append(message);
    for (const button of pane.querySelectorAll('button,select')) button.disabled = true;
  }
  async function refresh() {
    if (!contentReady() || signal.aborted) return;
    if (fetching) { again = true; return; }
    fetching = true;
    try {
      const next = await http.get(`/api/tables/${tableId}/modules`, { cache: 'no-store' });
      packages = await http.get('/api/module-packages');
      if (signal.aborted) return;
      const changed = next.moduleSetRevision !== state?.moduleSetRevision;
      state = next;
      render();
      showSystemRelease(next);
      if (changed) { await runtime.reconcile(next); render(); }
      if (changed || !areas.started) areas.start();
    } catch (error) {
      failed(error);
      if (!areas.started) areas.start();
    } finally {
      fetching = false;
      clearTimeout(timer);
      if (!signal.aborted) timer = setTimeout(refresh, again ? 0 : 15_000);
      again = false;
    }
  }
  async function configure(modules, replacements) {
    activationError = '';
    try {
      await http.post(`/api/tables/${tableId}/modules`, { modules, replacements, expectedRevision: state.moduleSetRevision });
    } catch (error) {
      if (error?.code === 'authentication_required' || error?.status === 401) { failed(error); return; }
      activationError = activationMessage(error);
    }
    await refresh();
    render();
  }
  /** The page is rendered with one release of the table's system; an update replaces it. */
  function showSystemRelease({ modules }) {
    const pkg = activeSystemPackage(packages, systemId, modules);
    if (!pkg) return;
    for (const [selector, value] of [['[data-table-system-name]', pkg.name], ['[data-table-system-version]', pkg.version]]) {
      const element = document.querySelector(selector);
      if (element && element.textContent !== value) element.textContent = value;
    }
  }
  function node(tag, text, className) { const element = document.createElement(tag); if (text) element.textContent = text; if (className) element.className = className; return element; }
  const STATUS = {
    failed: () => t('Could not start.'),
    previous: () => t('Written for the previous module API.'),
    incompatible: status => t('Requires module API {range}.', { range: status.requires }),
  };
  function render() {
    if (!pane) return;
    pane.classList.add('module-marketplace');
    const header = node('header', '', 'module-marketplace__header');
    header.append(node('h3', t('Installed extensions')));
    if (manage) {
      const browse = node('a', t('Marketplace'));
      browse.href = '/inside?section=marketplace'; browse.target = '_blank'; browse.rel = 'noopener';
      header.append(browse);
    }
    const error = node('p', activationError, 'module-marketplace__error');
    error.role = 'alert'; error.hidden = !activationError;
    const list = node('ul', '', 'module-marketplace__list'), modules = state?.modules ?? [];
    const visible = tablePackages(packages, systemId, modules);
    // The system is chosen elsewhere; it is listed here only to say that it did not start.
    const system = activeSystemPackage(packages, systemId, modules);
    if (system && STATUS[runtime.status.get(system.id)?.state]) visible.unshift(system);
    for (const pkg of visible) {
      const row = node('li', '', 'module-marketplace__item'), actions = node('div', '', 'module-marketplace__actions'), title = node('strong', pkg.name);
      row.dataset.packageId = pkg.id; row.dataset.packageVersion = pkg.version;
      const active = modules.some(row => row.id === pkg.id && row.version === pkg.version), status = active && runtime.status.get(pkg.id);
      if (STATUS[status?.state]) {
        const note = node('small', STATUS[status.state](status), 'module-marketplace__status');
        if (status.message && manage && status.state === 'failed') note.title = status.message;
        row.dataset.moduleState = status.state; title.append(note);
      }
      if (pkg.revoked) actions.append(node('span', t('Revoked')));
      else if (manage && !pkg.system) {
        const button = node('button', t(active ? 'Deactivate' : 'Activate'));
        button.type = 'button';
        button.onclick = async () => {
          button.disabled = true;
          const next = Object.fromEntries(modules.map(row => [row.id, row.version]));
          if (active) delete next[pkg.id]; else next[pkg.id] = pkg.version;
          await configure(next, Object.fromEntries(Object.entries(state.replacements).filter(([, id]) => next[id])));
          // The table's language is chosen when the page loads.
          if (pkg.locales && !activationError) location.reload();
        };
        actions.append(button);
      }
      row.append(title, actions); list.append(row);
    }
    pane.replaceChildren(header, error, ...visible.length ? [] : [node('p', t('No extensions installed.'))], list, ...choices(modules));
  }
  const AREA_NAMES = { sheet: 'Sheets', chat: 'Chat', dice: 'Dice results', combat: 'Combat', scenes: 'Scenes', actors: 'Actors', items: 'Items', journals: 'Journals' };
  /** Which module draws an area, only where more than one could. */
  function choices(modules) {
    const contested = Object.entries(areas.candidates()).filter(([, ids]) => ids.length > 1);
    if (!manage || !contested.length) return [];
    const group = node('fieldset', '', 'module-marketplace__replacements');
    group.append(node('legend', t('Content drawn by')));
    for (const [area, ids] of contested) {
      const label = node('label', t(AREA_NAMES[area])), select = node('select');
      for (const id of ids) select.add(new Option(names(id), id));
      if (!state.replacements[area]) select.add(new Option(t('Automatic'), ''), 0);
      select.value = state.replacements[area] ?? '';
      select.onchange = () => { select.disabled = true; void configure(Object.fromEntries(modules.map(row => [row.id, row.version])), { ...state.replacements, ...(select.value ? { [area]: select.value } : {}) }); };
      label.append(select); group.append(label);
    }
    return [group];
  }

  function close() {
    if (signal.aborted) return;
    scope.abort();
    clearTimeout(timer);
    observer.disconnect(); visibility.disconnect(); stopLanguage();
    void runtime.close();
    areas.start();
    for (const element of [...instances.keys()]) release(element);
    for (const dispose of disposers) dispose();
    toolbar.close(); renderer.close(); map.close();
  }
  const stopLanguage = translator.onChange(() => render());
  window.addEventListener('gravewright:modules.updated', () => void refresh(), { signal });
  window.addEventListener('gravewright:connected', () => void refresh(), { signal });
  window.addEventListener('gravewright:access-revoked', close, { signal });
  window.addEventListener('pagehide', close, { once: true });
  scan();
  afterContentReady(() => void refresh());
}
