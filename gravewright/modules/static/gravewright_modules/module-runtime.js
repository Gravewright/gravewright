import { Lifetime, ModuleError } from './lifetime.js';

const SETUP_MS = 15_000;

/**
 * Runs the browser code of a table's modules: imports each package's entry and calls its
 * setup(api). Modules run in the page, without isolation; the server authorizes every call.
 * One module that fails is turned off here alone, and its status says why.
 */
export class ModuleRuntime {
  /** `create(descriptor, life)` answers the api of one module; `changed` hears each status. */
  constructor({ create, report = console.error, changed = () => {}, importer = url => import(url), origin = globalThis.location?.origin, setupMs = SETUP_MS }) {
    Object.assign(this, { create, report, changed, importer, origin, setupMs });
  }
  active = new Map();
  status = new Map();
  revision = '0';
  queue = Promise.resolve();
  closed = false;

  /** Starts, stops and keeps modules until exactly those of `state` run. */
  reconcile(state) {
    const next = this.queue.then(() => this.apply(state));
    this.queue = next.catch(this.report);
    return next;
  }
  async apply({ modules, moduleSetRevision }) {
    if (this.closed) return;
    this.revision = moduleSetRevision;
    const wanted = new Map(modules.map(descriptor => [descriptor.id, descriptor]));
    const same = ({ descriptor }, next) => next && descriptor.version === next.version && descriptor.baseUrl === next.baseUrl
      && descriptor.entry === next.entry && !next.incompatible;
    for (const [id, running] of [...this.active].reverse()) if (!same(running, wanted.get(id))) await this.stop(id);
    for (const id of this.status.keys()) if (!wanted.has(id)) this.status.delete(id);
    const starting = modules.filter(({ id }) => !this.active.has(id));
    // Packages load side by side; setup runs in the order of the table.
    const loaded = starting.map(descriptor => descriptor.incompatible || descriptor.entry === undefined ? null
      : this.load(descriptor).then(entry => ({ entry }), error => ({ error })));
    for (const [index, descriptor] of starting.entries()) {
      if (this.closed) return;
      if (descriptor.incompatible) { this.set(descriptor.id, { state: 'incompatible', requires: descriptor.incompatible }); continue; }
      if (!loaded[index]) { this.status.delete(descriptor.id); continue; }
      const { entry, error } = await loaded[index];
      if (error) this.failed(descriptor.id, error);
      else await this.start(descriptor, entry);
    }
  }
  async load(descriptor) {
    const base = new URL(descriptor.baseUrl, this.origin), url = new URL(descriptor.entry, base);
    if (base.origin !== this.origin || !base.pathname.startsWith('/api/module-packages/') || !url.href.startsWith(base.href) || url.search || url.hash)
      throw new ModuleError('invalid_data', 'The package has an invalid address.');
    const { default: entry } = await this.importer(url.href);
    if (typeof entry?.setup === 'function') return entry;
    if (['start', 'register', 'stop'].some(name => typeof entry?.[name] === 'function'))
      throw Object.assign(new ModuleError('unavailable', 'Written for the previous module API.'), { previous: true });
    throw new ModuleError('invalid_data', 'The package does not export { setup(api) }.');
  }
  async start(descriptor, entry) {
    const { id } = descriptor, life = new Lifetime(error => this.report(error, id));
    this.active.set(id, { descriptor, life });
    let timer;
    try {
      const api = this.create(descriptor, life);
      const late = new Promise((_, reject) => {
        timer = setTimeout(() => reject(new ModuleError('unavailable', 'The module took too long to start.')), this.setupMs);
      });
      await Promise.race([life.wait(async () => entry.setup(api)), late]);
      this.set(id, { state: 'running' });
    } catch (error) {
      if (life.signal.aborted) return;
      this.active.delete(id);
      await life.close();
      this.failed(id, error);
    } finally { clearTimeout(timer); }
  }
  failed(id, error) {
    this.set(id, { state: error?.previous ? 'previous' : 'failed', message: String(error?.message ?? error) });
    this.report(error, id);
  }
  set(id, status) { this.status.set(id, status); this.changed(id, status); }
  async stop(id) {
    const running = this.active.get(id);
    this.active.delete(id);
    this.status.delete(id);
    await running?.life.close();
  }
  close() {
    this.closed = true;
    for (const { life } of this.active.values()) void life.close();
    this.active.clear();
    this.status.clear();
    return this.queue;
  }
}
