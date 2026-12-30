import { presentationCall } from './presentation-api.js';
import { HttpClient, ApiError } from './http-client.js';
import { ModuleError } from './lifetime.js';
import { createFileCaller, domainTiming } from './file-api.js';

const CODES = new Set(['not_found', 'permission_denied', 'invalid_data', 'conflict', 'unavailable', 'cancelled', 'stale_context', 'limit']);
const QUESTIONS = new Set(['get', 'find', 'count']);
const MAX_QUESTION = 7000;
const segment = value => encodeURIComponent(value);

/** The server's side of a module: every request names the module and the table's module set. */
export class ModuleBridge {
  constructor(tableId, revision, { http = new HttpClient(), scene = () => undefined } = {}) {
    Object.assign(this, { tableId, revision, http, scene });
  }
  path(id, action) { return `/api/tables/${segment(this.tableId)}/modules/${segment(id)}/${action}`; }

  async post(id, action, body, signal, timing = {}) {
    try {
      return (await this.http.post(this.path(id, action), { ...body, moduleSetRevision: this.revision() }, { signal, ...timing })).value;
    } catch (error) {
      throw signal?.aborted ? new ModuleError('cancelled') : normalized(error);
    }
  }
  /** A question that changes nothing goes in the address: a streamer may send no other request. */
  async ask(id, action, body, signal) {
    const question = encodeURIComponent(JSON.stringify({ ...body, moduleSetRevision: this.revision() }));
    if (question.length > MAX_QUESTION) throw new ModuleError('limit', 'The filter is too long.');
    try {
      return (await this.http.get(`${this.path(id, action)}?question=${question}`, { signal, cache: 'no-store' })).value;
    } catch (error) {
      throw signal?.aborted ? new ModuleError('cancelled') : normalized(error);
    }
  }
  /** What a domain call names when it does not name a scene: the one this member is viewing. */
  located(domain, method, payload) {
    const campaign = domain === 'mindmaps' || domain === 'journals' && ['resources', 'resolve'].includes(method);
    const scene = this.scene();
    if (campaign || !scene || Object.hasOwn(payload, 'sceneId') || Object.hasOwn(payload, 'mapId')) return payload;
    return { ...payload, sceneId: scene, mapId: scene };
  }
  /** The adapters createDomainApi needs, for one module and optionally one presented document. */
  domain(id, life, ticket) {
    const call = (domain, method, payload, options = {}) => life.wait(async signal => {
      if (domain === 'table' && method === 'presentation')
        return this.http.get(`/api/containers/${segment(this.tableId)}/document-presentation/${segment(payload.ticket)}`, { signal, cache: 'no-store' });
      encodeJson(payload);
      if (domain === 'levels' && ['state', 'list'].includes(method) || domain === 'visibility' && method === 'query')
        return this.ask(id, 'api', { domain, method, payload: this.located(domain, method, payload) }, signal);
      return this.post(id, 'api', { domain, method, payload: this.located(domain, method, payload),
        requestId: options.requestId ?? crypto.randomUUID() }, signal, domainTiming(domain, method, options));
    }, options.signal);
    if (ticket) return { call: presentationCall(call, ticket) };
    const bridge = this;
    const identity = { moduleId: id, tableId: this.tableId, get moduleSetRevision() { return bridge.revision(); } };
    return { call, files: createFileCaller({ http: this.http, life, identity, path: this.path(id, 'files') }) };
  }
  live(id, life) {
    return body => life.wait(signal => { encodeJson(body); return this.post(id, 'live', body, signal); });
  }
  presentations(id, life) {
    return body => life.wait(signal => {
      encodeJson(body);
      if (['clock', 'list'].includes(body.action)) return this.ask(id, 'presentations', body, signal);
      return this.post(id, 'presentations', { ...body, requestId: body.requestId ?? crypto.randomUUID() }, signal);
    });
  }
  database(id, life) {
    return body => life.wait(signal => {
      encodeJson(body);
      return QUESTIONS.has(body.action) ? this.ask(id, 'database', body, signal) : this.post(id, 'database', body, signal);
    });
  }
  execution(id, life) {
    return (surface, action, payload, options = {}) => life.wait(signal => {
      encodeJson(payload);
      const body = { action, payload };
      if (['get', 'list', 'read'].includes(action)) return this.ask(id, surface, body, signal);
      return this.post(id, surface, { ...body, requestId: options.requestId ?? crypto.randomUUID() }, signal);
    }, options.signal);
  }
  card(id, life, payload) {
    return life.wait(signal => { encodeJson(payload); return this.post(id, 'card', { payload, requestId: crypto.randomUUID() }, signal); });
  }

  /** The package's files. The private ones have an address of the table, which decides who reads each. */
  assets(descriptor, life) {
    const from = base => {
      const url = path => {
        life.check();
        if (typeof path !== 'string' || path.split('/').some(part => !part || part === '.' || part === '..') || /[\\%?#:\x00]/.test(path))
          throw new ModuleError('invalid_data', 'Invalid package path.');
        return new URL(path, base).href;
      };
      const bytes = path => life.wait(async signal => {
        const response = await fetch(url(path), { signal, credentials: 'same-origin' });
        if (!response.ok) throw new ModuleError(response.status === 404 ? 'not_found' : 'unavailable', `${path} is not in the package.`);
        return response.arrayBuffer();
      });
      const text = async path => new TextDecoder().decode(await bytes(path));
      const json = async path => {
        try { return JSON.parse(await text(path)); }
        catch (error) { throw error instanceof SyntaxError ? new ModuleError('invalid_data', `${path} is not JSON.`) : error; }
      };
      return { url, text, json, bytes };
    };
    const address = this.path(descriptor.id, 'private');
    const list = () => life.wait(async signal => {
      try { return (await this.http.get(address, { signal, cache: 'no-store' })).value; }
      catch (error) { throw signal.aborted ? new ModuleError('cancelled') : normalized(error); }
    });
    return Object.freeze({ ...from(new URL(descriptor.baseUrl, location.origin)),
      private: Object.freeze({ ...from(new URL(`${address}/`, location.origin)), list }) });
  }
  /** One file of this site, telling how much of it arrived. */
  async file(url, signal, progress) {
    try {
      return (await this.http.download(url, { signal, cache: 'no-cache', onProgress: progress && (({ loaded, total }) => progress(total ? loaded / total : undefined)) })).blob;
    } catch (error) { throw signal?.aborted ? new ModuleError('cancelled') : normalized(error); }
  }

  storage(id, life) {
    const saved = scope => {
      const call = (action, key, rest = {}) => life.wait(signal => {
        encodeJson(rest);
        return this.post(id, 'storage', { scope, action, key, ...rest }, signal);
      });
      return Object.freeze({
        get: key => call('get', key), list: (prefix = '') => call('list', prefix),
        set: (key, value, options) => call('set', key, { value, ...options }),
        delete: (key, options) => call('delete', key, options),
      });
    };
    const local = work => async (name, value) => {
      life.check();
      if (typeof name !== 'string' || !name || name.length > 240) throw new ModuleError('invalid_data');
      try { return work(`gravewright.module.${id}.${name}`, value); }
      catch (error) { throw normalized(error); }
    };
    return Object.freeze({ user: saved('user'), table: saved('table'), local: Object.freeze({
      get: local(key => JSON.parse(localStorage.getItem(key) ?? 'null')),
      set: local((key, value) => {
        const encoded = encodeJson(value);
        if (new TextEncoder().encode(encoded).length > 256 * 1024) throw new ModuleError('limit', 'A stored value takes at most 256 KB.');
        localStorage.setItem(key, encoded);
      }),
      delete: local(key => localStorage.removeItem(key)),
    }) });
  }
}

export function normalized(error) {
  if (error instanceof ModuleError) return error;
  const code = CODES.has(error?.code) ? error.code
    : error?.code === 'stream_read_only' ? 'permission_denied'
    : error?.code === 'invalid_request' || error instanceof SyntaxError ? 'invalid_data' : 'unavailable';
  // The server explains module errors; without an explanation the code is the message.
  return new ModuleError(code, error instanceof ApiError && error.details?.message ? error.details.message : code);
}
export function encodeJson(value) {
  try {
    return JSON.stringify(value, (_, entry) => {
      if (typeof entry === 'function' || typeof entry === 'symbol' || typeof entry === 'bigint' || typeof entry === 'number' && !Number.isFinite(entry)) throw new Error();
      return entry;
    });
  } catch { throw new ModuleError('invalid_data', 'The value must be JSON.'); }
}
