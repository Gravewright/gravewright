import { Lifetime, ModuleError } from './lifetime.js';
import { DOMAIN_NAMES } from './generated.js';
import { setRollResultVisible } from './roll-results.js';

/** Host UI extensions. Module registrations remain owned by ModuleRuntime. */
export class SurfaceRegistry {
  registrations = new Map();
  surfaces = new Set();
  closed = false;
  constructor(createApi, report = console.error) {
    this.createApi = createApi;
    this.report = report;
    this.public = Object.freeze({ register: this.register.bind(this) });
  }
  register(domain, declaration) {
    if (this.closed) throw new ModuleError('stale_context');
    if (![...DOMAIN_NAMES, 'app.shell', 'inside.content'].includes(domain)) throw new ModuleError('invalid_data');
    const entry = typeof declaration === 'function' ? { mount: declaration } : { ...declaration };
    entry.mode ??= 'augment';
    if (typeof entry.mount !== 'function' || !['augment', 'replace'].includes(entry.mode)) throw new ModuleError('invalid_data');
    if (['token.conditions', 'scene.travel'].includes(domain) && entry.mode !== 'augment') throw new ModuleError('invalid_data');
    if (entry.types !== undefined) {
      if (!['actor.sheet', 'token.sheet'].includes(domain) || !Array.isArray(entry.types) || !entry.types.length || entry.types.some(type => typeof type !== 'string' || !type.length) || new Set(entry.types).size !== entry.types.length) throw new ModuleError('invalid_data');
      entry.types = [...entry.types];
    }
    const entries = this.registrations.get(domain) ?? new Set();
    if (entry.mode === 'replace' && [...entries].some(e => e.mode === 'replace' && (!entry.types || !e.types || entry.types.some(type => e.types.includes(type))))) throw new ModuleError('conflict');
    entries.add(entry);
    this.registrations.set(domain, entries);
    for (const surface of this.surfaces) if (surface.domain === domain) this.mount(surface, entry);
    return () => {
      entries.delete(entry);
      if (!entries.size) this.registrations.delete(domain);
      for (const surface of this.surfaces) {
        void surface.mounts.get(entry)?.close();
        surface.mounts.delete(entry);
      }
    };
  }
  attach(element, domain, context) {
    if (this.closed) throw new ModuleError('stale_context');
    const surface = { element, domain, context: structuredClone(context), mounts: new Map() };
    this.surfaces.add(surface);
    for (const entry of this.registrations.get(domain) ?? []) this.mount(surface, entry);
    return () => {
      this.surfaces.delete(surface);
      for (const life of surface.mounts.values()) void life.close();
      surface.mounts.clear();
    };
  }
  mount(surface, entry) {
    if (entry.types && !entry.types.includes(surface.context.actorType)) return;
    const life = new Lifetime(this.report);
    surface.mounts.set(entry, life);
    const root = surface.element.ownerDocument.createElement('div');
    root.className = 'gw-api-surface';
    const native = [...surface.element.children].filter(el => !el.classList.contains('gw-api-surface') && !el.classList.contains('gw-module-surface'));
    const hidden = native.map(el => el.hidden);
    const coordinated = entry.mode === 'replace' && surface.domain === 'dice.result'
      && setRollResultVisible(surface.element, life, false);
    if (entry.mode === 'replace' && !coordinated) native.forEach(el => { el.hidden = true; });
    surface.element.append(root);
    life.onDispose(() => {
      root.remove();
      if (coordinated) setRollResultVisible(surface.element, life, true);
      else if (entry.mode === 'replace') native.forEach((el, i) => { el.hidden = hidden[i]; });
    });
    const api = this.createApi(surface.context, life);
    void life.wait(() => entry.mount({ root, context: freezeContext(structuredClone(surface.context)), api,
      signal: life.signal, onDispose: life.onDispose })).catch(error => {
      void life.close();
      if (error.code !== 'stale_context') this.report(error);
    });
  }
  close() {
    this.closed = true;
    for (const surface of this.surfaces) for (const life of surface.mounts.values()) void life.close();
    this.surfaces.clear();
    this.registrations.clear();
  }
}

function freezeContext(value) {
  if (value && typeof value === 'object') {
    for (const child of Object.values(value)) freezeContext(child);
    Object.freeze(value);
  }
  return value;
}
