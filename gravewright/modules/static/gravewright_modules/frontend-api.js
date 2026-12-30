import { HttpClient } from './http-client.js';
import { Lifetime, ModuleError } from './lifetime.js';
import { createDomainApi, createEvents } from './domain-api.js';
import { createTranslator } from './i18n.js';
import { mountModal } from '/static/gravewright_table/modal.js';
import { createUiApi, setModalHost } from './modal-api.js';
import { createFileCaller, domainTiming } from './file-api.js';
import { createGlobalApi } from './global-api.js';
import { presentationCall } from './presentation-api.js';

setModalHost(mountModal, document);

// The page's own API. Modules receive theirs in setup(api); see module-api.js.
const page = new Lifetime();
const http = new HttpClient(undefined, () => page.signal);
const segment = value => encodeURIComponent(value);

export function tableApi(tableId, sceneId, life = page, presentationTicket) {
  // Binding another table enables HTTP reads/writes; it does not open its socket.
  const context = { tableId, ...(sceneId ? { sceneId } : {}) };
  const call = (domain, method, payload, options) => life.wait(async signal => {
    if (!tableId) throw new ModuleError('stale_context', 'Choose a table with gravewright.forTable(tableId).');
    if(domain==='table'&&method==='presentation')return http.get(`/api/containers/${segment(tableId)}/document-presentation/${segment(payload.ticket)}`,{signal,cache:'no-store'});
    const currentScene = tableId === document.querySelector('#table-workspace')?.dataset.tableId
      ? window.gravewrightMaps?.current?.id : undefined;
    const campaignRead = domain === 'mindmaps' || domain === 'journals' && ['resources', 'resolve'].includes(method);
    if (!sceneId && !campaignRead && !Object.hasOwn(payload, 'sceneId') && !Object.hasOwn(payload, 'mapId') && currentScene)
      payload = { ...payload, sceneId: currentScene, mapId: currentScene };
    if (sceneId) {
      if (['clocks', 'clues', 'mindmaps'].includes(domain) && payload.scopeSceneId != null && payload.scopeSceneId !== sceneId) throw new ModuleError('stale_context');
      if (domain === 'maps' && method === 'navigate' && ['sceneId', 'mapId'].some(key => Object.hasOwn(payload, key) && payload[key] == null))
        throw new ModuleError('stale_context');
      if (['sceneId', 'mapId'].some(key => payload[key] && payload[key] !== sceneId)) throw new ModuleError('stale_context');
      payload = { ...payload, sceneId, mapId: sceneId };
    }
    if (domain === 'levels' && ['state', 'list'].includes(method)) {
      const question = encodeURIComponent(JSON.stringify({ domain, method, payload }));
      return (await http.get(`/api/tables/${segment(tableId)}/api?question=${question}`, { signal, cache: 'no-store' })).value;
    }
    if (domain === 'journals' && method === 'state') {
      return http.get(`/api/containers/${segment(tableId)}/journals`,
        { signal, cache: 'no-store', ...domainTiming(domain, method, options) });
    }
    if (['clocks', 'clues', 'mindmaps'].includes(domain) && method === 'state') {
      if (payload.sceneId != null && payload.mapId != null && payload.sceneId !== payload.mapId)
        throw new ModuleError('invalid_data');
      const query = new URLSearchParams();
      const selectedScene = payload.sceneId ?? payload.mapId;
      if (selectedScene != null) query.set('sceneId', selectedScene);
      // Guest stream sessions retain their HTTP write ban; state uses the native read route.
      return http.get(`/api/containers/${segment(tableId)}/modules-native/${domain}${query.size ? `?${query}` : ''}`,
        { signal, cache: 'no-store', ...domainTiming(domain, method, options) });
    }
    if (domain === 'mindmaps' && ['read', 'resources', 'resolve'].includes(method)) {
      const query = new URLSearchParams({ payload: JSON.stringify(payload) });
      return http.get(`/api/containers/${segment(tableId)}/mindmaps-read/${segment(method)}?${query}`,
        { signal, cache: 'no-store', ...domainTiming(domain, method, options) });
    }
    if (domain === 'journals' && ['resources', 'resolve'].includes(method)) {
      const allowed = new Set(['sceneId', 'mapId', ...(method === 'resolve' ? ['reference'] : ['query', 'kinds', 'limit'])]);
      if (Object.keys(payload).some(key => !allowed.has(key))) throw new ModuleError('invalid_data');
      const query = new URLSearchParams();
      if (method === 'resolve') query.set('reference', JSON.stringify(payload.reference));
      else {
        if (payload.query !== undefined) query.set('query', payload.query);
        if (payload.kinds !== undefined) query.set('kinds', JSON.stringify(payload.kinds));
        if (payload.limit !== undefined) query.set('limit', payload.limit);
      }
      if (Object.hasOwn(payload, 'sceneId') && Object.hasOwn(payload, 'mapId') && payload.sceneId !== payload.mapId)
        throw new ModuleError('invalid_data');
      const selectedScene = payload.sceneId ?? payload.mapId;
      if (selectedScene != null) query.set('sceneId', selectedScene);
      return http.get(`/api/containers/${segment(tableId)}/journals/${segment(method)}?${query}`,
        { signal, cache: 'no-store', ...domainTiming(domain, method, options) });
    }
    const result = await http.post(`/api/tables/${segment(tableId)}/api`, {
      domain, method, payload, requestId: options.requestId ?? crypto.randomUUID(),
    }, { signal, ...domainTiming(domain, method, options) });
    return result.value;
  }, options.signal);
  const files = createFileCaller({ http, life, identity: context, path: `/api/tables/${segment(tableId)}/files`,
    ensure: () => { if (!tableId) throw new ModuleError('stale_context'); } });
  return createDomainApi(presentationTicket ? presentationCall(call,presentationTicket) : call, { context, files: presentationTicket ? undefined : files, i18n: createTranslator('gravewright', life), events: createEvents(window, life, context,
    domain => call(domain === 'maps.layers' ? 'maps' : domain, domain === 'maps.layers' ? 'layers' : 'state', {}, {})), ui: createUiApi(life) });
}

const globalApi = createGlobalApi(http, page);
const tableId = document.querySelector('#table-workspace')?.dataset.tableId;
export const gravewright = Object.freeze({
  ...tableApi(tableId), forTable: (id, { sceneId } = {}) => tableApi(id, sceneId),
  ...globalApi,
});
Object.defineProperty(window, 'gravewright', { value: gravewright, configurable: true });
window.addEventListener('pagehide', () => { void page.close(); }, { once: true });
window.addEventListener('gravewright:access-revoked', () => { void page.close(); }, { once: true });
