import { FRONTEND_CONTRACT } from './frontend-contract.js';
import { ModuleError } from './lifetime.js';
import { createDomainApi, createEvents } from './domain-api.js';
import { createTranslator } from './i18n.js';
import { areaCommands } from './areas.js';
import { Quota, readHandler } from './commands.js';
import { iconElement, iconUrl, showNotice } from './elements.js';
import { createDatabase } from './database.js';
import { createExecution } from './execution.js';
import { createLive } from './live.js';
import { createPresentations } from './synchronized-presentations.js';
import { createPdf } from './pdf.js';
import { createScreen } from './screen.js';
import { createStyles } from './styles.js';
import { checkPoint } from './map-area.js';
import { RESERVED_COMMANDS, followTokens, hasCommand, onTableReady, provideCommand } from './table-hooks.js';

const { areas: AREAS, domains: RENAMED, moved: MOVED } = FRONTEND_CONTRACT.modules;
const GENERAL = ['onOpen', 'onClose', 'onChange', 'open', 'addButton', 'addMenu', 'addSection', 'replace', 'root'];
// The invalidation each area's onChange follows; the others report their own changes.
const EVENTS = { chat: 'chat.changed', combat: 'combat.changed', tokens: 'tokens.changed', scenes: 'maps.changed', objects: 'maps.layersChanged',
  ...Object.fromEntries(['actors', 'items', 'journals', 'cards', 'audio', 'compendiums', 'trade', 'clocks', 'clues', 'mindmaps'].map(name => [name, `${name}.changed`])) };
const clone = value => value === undefined || value === null ? null : structuredClone(value);

/** The `api` one module receives in setup(api). */
export function createModuleApi({ descriptor, life, bridge, areas, map, renderer, toolbar, store, member, table, report, shortcut }) {
  const { id } = descriptor, translator = createTranslator(id, life), host = createTranslator();
  const assets = bridge.assets(descriptor, life), own = error => report(error, id);
  const styles = createStyles({ life, assets, report: own });
  const module = {
    id, name: descriptor.name ?? id, life, styles, quota: new Quota(),
    checkIcon(name) { if (name !== undefined && name !== null) iconUrl(name, assets.url); },
    icon: (name, doc = document) => name ? iconElement(doc, iconUrl(name, assets.url)) : null,
    /** Runs what somebody clicked: a failure is shown to them and reported as this module's. */
    async act(work, button) {
      if (button?.hasAttribute('aria-busy')) return;
      button?.setAttribute('aria-busy', 'true');
      try { await work(); }
      catch (error) {
        if (life.signal.aborted || error?.code === 'cancelled') return;
        own(error);
        showNotice(host.t(error?.message || 'The module could not finish this.'), button?.ownerDocument ?? document);
      } finally { button?.removeAttribute('aria-busy'); }
    },
  };
  const { call, files } = bridge.domain(id, life), data = createDomainApi(call, { files });
  const read = domain => {
    const [name, method] = domain === 'maps.layers' ? ['maps', 'layers'] : [domain, 'state'];
    return data[name][method]({});
  };
  /** onChange of an area with data: follows the scene this member has open. */
  const watch = (event, handler) => {
    let stop = () => {}, scene;
    const follow = () => {
      const next = bridge.scene();
      if (scene !== undefined && next === scene) return;
      scene = next ?? null; stop();
      stop = createEvents(window, life, { tableId: bridge.tableId, ...(next ? { sceneId: next } : {}) }, read).on(event, value => {
        try { Promise.resolve(handler(value)).catch(own); } catch (error) { own(error); }
      });
    };
    follow();
    window.addEventListener('gravewright:module-scene', follow);
    const end = () => { window.removeEventListener('gravewright:module-scene', follow); if (!life.signal.aborted) stop(); };
    const unlink = life.link(end);
    return Object.freeze({ remove() { unlink(); end(); } });
  };

  /** A journey changes with the layers of its scene, which only carry a part of it. */
  const travelled = handler => {
    let seen, latest = 0;
    return watch('maps.layersChanged', async ({ sceneId, travel }) => {
      const turn = ++latest, state = travel?.enabled || seen === undefined || seen.enabled ? await data.maps.travel({ sceneId }) : seen;
      const changed = JSON.stringify(state) !== JSON.stringify(seen);
      if (turn !== latest || !changed) return;
      seen = state;
      return handler(structuredClone(state));
    });
  };

  const api = {};
  for (const [area, commands] of Object.entries(AREAS)) {
    const native = data[RENAMED[area] ?? area], target = api[area] = {};
    if (native) for (const [name, value] of Object.entries(native)) if (!Object.hasOwn(MOVED, `${RENAMED[area] ?? area}.${name}`)) target[name] = value;
    const shared = areas.commands(module, area), allowed = areaCommands(area);
    for (const name of GENERAL) {
      if (!allowed.has(name)) { refuse(target, area, name); continue; }
      if (name === 'root') continue;
      target[name] = shared[name];
    }
    if (EVENTS[area] && commands.includes('onChange')) target.onChange = handler => watch(EVENTS[area], readHandler(`api.${area}.onChange`, handler));
    if (area === 'travel') target.onChange = handler => { readHandler('api.travel.onChange', handler); return travelled(handler); };
    if (allowed.has('root')) Object.defineProperty(target, 'root', { enumerable: true, get() {
      life.check();
      if (area === 'sheet') throw new ModuleError('unavailable', 'api.sheet has no root: use sheet.root inside api.sheet.onOpen.');
      return area === 'map' ? layer() : area === 'toolbar' ? toolbar.bar : areas.find(area)[0]?.element ?? null;
    } });
    if (allowed.has('open')) target.open = documentId => { life.check(); return table.open(area, documentId); };
  }
  /** This module's own transparent layer over the map. */
  let moduleLayer;
  function layer() {
    if (!moduleLayer) {
      moduleLayer = document.createElement('div');
      moduleLayer.className = 'gw-map-layer__module'; moduleLayer.dataset.module = id;
      map.layer.prepend(moduleLayer);
      life.onDispose(() => moduleLayer.remove());
    }
    return moduleLayer;
  }

  for (const [from, to] of Object.entries(MOVED)) {
    const [domain, method] = from.split('.'), [area, name] = to.split('.');
    api[area][name] = data[domain][method];
  }
  api.scenes.levels = Object.freeze({ ...data.levels });
  api.visibility = Object.freeze({ query: data.visibility.query });
  Object.defineProperty(api.map, 'level', { enumerable: true, get: () => map.current()?.levelId ?? null });
  api.map.setLevel = (levelId, options) => {
    life.check();
    if (!bridge.scene()) throw new ModuleError('unavailable');
    return data.levels.select({ sceneId: bridge.scene(), levelId }, options);
  };

  Object.defineProperty(api.toolbar, 'tool', { enumerable: true, get: () => toolbar.current(module) });
  api.toolbar.select = tool => { life.check(); toolbar.select(module, tool); };
  api.toolbar.addButton = (first, second) => { life.check(); return toolbar.add(module, first, second, shortcut); };
  api.toolbar.onChange = handler => {
    readHandler('api.toolbar.onChange', handler);
    const stop = toolbar.onChange(() => { try { handler(api.toolbar.tool); } catch (error) { own(error); } }, life);
    return Object.freeze({ remove: stop });
  };

  const { send } = api.chat;
  api.chat.send = (message, options) => send(typeof message === 'string' ? { text: message } : message, options);
  api.chat.onMessage = handler => {
    const added = areas.add(module, 'message', 'open', { run: readHandler('api.chat.onMessage', handler) });
    return Object.freeze({ remove: added.remove });
  };
  api.chat.command = (name, handler) => {
    life.check();
    const given = typeof handler === 'function' ? { run: handler } : handler ?? {};
    if (typeof name !== 'string' || !/^[a-z][a-z0-9-]{0,30}$/.test(name)) throw new ModuleError('invalid_data', 'A chat command uses lowercase letters, numbers and hyphens.');
    readHandler('api.chat.command', given.run);
    if (RESERVED_COMMANDS.has(name) || hasCommand(name)) throw new ModuleError('conflict', `The chat command /${name} is already in use.`);
    const stop = provideCommand(name, { label: given.label ?? module.name, run: given.run }), unlink = life.link(stop);
    return Object.freeze({ remove() { unlink(); stop(); } });
  };
  const actions = new Set();
  api.chat.action = (name, handler) => {
    life.check();
    if (typeof name !== 'string' || !name) throw new ModuleError('invalid_data', 'api.chat.action needs a name.');
    if (actions.has(name)) throw new ModuleError('conflict', `api.chat.action "${name}" already exists.`);
    readHandler('api.chat.action', handler);
    actions.add(name);
    // The card keeps only the name of its action, so its buttons work after a reload too.
    const contribution = areas.add(module, 'message', 'open', { run(message) {
      const card = message.card?.module === id ? message.card : undefined;
      const buttons = (card?.buttons ?? []).filter(button => button.action === name).map(button => message.addButton({
        label: button.label, for: button.for, run: () => handler({ message, data: clone(button.data) }) }));
      return () => buttons.forEach(button => button.remove());
    } });
    const stop = () => { actions.delete(name); contribution.remove(); }, unlink = life.link(stop);
    return Object.freeze({ remove() { unlink(); stop(); } });
  };
  areas.add(module, 'message', 'card', {});
  api.chat.addCard = card => {
    life.check();
    if (!card || typeof card !== 'object') return Promise.reject(new ModuleError('invalid_data', 'api.chat.addCard takes an object.'));
    const scene = bridge.scene(), { style, ...rest } = card;
    return bridge.card(id, life, { ...(scene ? { sceneId: scene } : {}), ...rest, ...(style ? { style: styles.pathOf(style) } : {}) });
  };
  api.dice.onRoll = handler => {
    const added = areas.add(module, 'message', 'roll', { run: readHandler('api.dice.onRoll', handler) });
    return Object.freeze({ remove: added.remove });
  };

  Object.defineProperty(api.map, 'scene', { enumerable: true, get: () => clone(table.scene()) });
  Object.assign(api.map, {
    pick: kind => { life.check(); return map.pick(kind, life); },
    attach: (point, element, options) => { life.check(); return map.attach({ point: checkPoint(point) }, element, options, module); },
    focus: point => { life.check(); map.focus(point); },
    toScreen: point => { life.check(); return map.toScreen(point); },
    toMap: point => { life.check(); return map.toMap(point); },
  });
  Object.defineProperty(api.tokens, 'selected', { enumerable: true, get() {
    const ids = new Set(window.gravewrightTokenSelection ?? []);
    return map.tokens().filter(token => ids.has(token.id)).map(clone);
  } });
  api.tokens.attach = (token, element, options) => {
    life.check();
    const tokenId = typeof token === 'string' ? token : token?.id;
    if (typeof tokenId !== 'string') throw new ModuleError('invalid_data', 'api.tokens.attach takes a token or its id.');
    return map.attach({ token: tokenId }, element, options, module);
  };
  const listen = (name, handler, start) => {
    life.check(); readHandler(name, handler);
    const run = value => { try { Promise.resolve(handler(value)).catch(own); } catch (error) { own(error); } };
    const stop = start(run), unlink = life.link(stop);
    return Object.freeze({ remove() { unlink(); stop(); } });
  };
  api.tokens.onSelect = handler => listen('api.tokens.onSelect', handler, run => {
    const tell = () => run(api.tokens.selected);
    window.addEventListener('gravewright:token-selection', tell);
    return () => window.removeEventListener('gravewright:token-selection', tell);
  });
  api.tokens.onMove = handler => listen('api.tokens.onMove', handler, run => {
    let before = new Map(), scene;
    return followTokens(({ sceneId, rows }) => {
      const now = new Map(rows.map(token => [token.id, `${token.gridX}:${token.gridY}`]));
      if (sceneId === scene) for (const token of rows) if (before.has(token.id) && before.get(token.id) !== now.get(token.id)) run({ token: clone(token) });
      before = now; scene = sceneId;
    });
  });

  api.renderer = renderer.forModule(id, life, own);
  const presentations = createPresentations({ store, send: bridge.presentations(id, life), renderer: api.renderer,
    module: id, life, scene: () => ({ id: bridge.scene(), levelId: map.current()?.levelId ?? null }), report: own });
  const sources = new WeakSet(), live = createLive({ store, send: bridge.live(id, life), module: id, life, report: own });
  api.live = Object.freeze({ ...live, ...presentations, value(name, options) { const value = live.value(name, options); sources.add(value); return value; } });
  module.api = api;
  api.screen = createScreen({ module, role: member.role, t: host.t, sources, report: own });

  api.pdf = createPdf({ module, url: assets.url, download: (...given) => bridge.file(...given), screen: api.screen, report: own });

  api.database = createDatabase({ send: bridge.database(id, life), life });
  Object.assign(api, createExecution({ send: bridge.execution(id, life), life, report: own }));

  Object.assign(api, {
    version: FRONTEND_CONTRACT.version, id, me: Object.freeze({ ...member }), t: translator.t, i18n: translator,
    storage: bridge.storage(id, life), assets, styles: styles.api, signal: life.signal, table: data.table,
    capabilities: data.capabilities,
    onReady: handler => listen('api.onReady', handler, run => onTableReady(() => run())),
    onStop: cleanup => life.onDispose(readHandler('api.onStop', cleanup)),
  });
  for (const value of Object.values(api)) if (value && typeof value === 'object') Object.freeze(value);
  return { api: Object.freeze(api), module };
}

/** A general command where it does not apply answers with the area's name. */
function refuse(target, area, name) {
  const error = () => new ModuleError('unavailable', `api.${area} has no ${name}.`);
  if (name === 'root') Object.defineProperty(target, name, { get() { throw error(); } });
  else target[name] = () => { throw error(); };
}
