import { ModuleError } from './lifetime.js';
import { serverNow } from './table-hooks.js';

const SEEN_MS = 3000, RETRIES = 5, ENDING_MS = 2000;
const WRITE_OPTIONS = new Set(['audience', 'expires']);
const freeze = value => {
  if (value && typeof value === 'object') { Object.values(value).forEach(freeze); Object.freeze(value); }
  return value;
};

/**
 * What modules share live, as this member receives it. The table's socket brings the
 * whole state each time; the store tells each value and list what changed in it.
 */
export class LiveStore {
  constructor({ now = serverNow, schedule = (work, delay) => setTimeout(work, delay), cancel = id => clearTimeout(id), report = console.error } = {}) {
    Object.assign(this, { now, schedule, cancel, report });
  }
  entries = new Map();
  presentations = new Map();
  readers = new Set();
  received = false;
  receive({ entries = [], presentations = [], serverTime } = {}) {
    this.received = true;
    this.serverTime = serverTime;
    this.presentations = new Map(presentations.map(row => [row.id, freeze(structuredClone(row))]));
    this.entries = new Map(entries.map(row => [row.id, freeze(structuredClone(row))]));
    this.settle();
  }
  updatePresentations(rows) {
    this.presentations = new Map(rows.map(row => [row.id, freeze(structuredClone(row))]));
    this.settle();
  }
  /** Everybody's copy of an entry ends at the same moment, without waiting for the server. */
  settle() {
    this.cancel(this.timer);
    const now = this.now();
    let next = Infinity;
    for (const [id, row] of this.entries) {
      if (row.expiresAt === null) continue;
      if (row.expiresAt <= now) this.entries.delete(id);
      else next = Math.min(next, row.expiresAt);
    }
    if (next < Infinity) this.timer = this.schedule(() => this.settle(), Math.min(next - now, 2 ** 31 - 1));
    for (const reader of [...this.readers]) reader();
  }
  rows(module, name, list) {
    return [...this.entries.values()].filter(row => row.module === module && row.name === name && row.list === list);
  }
  read(reader) { this.readers.add(reader); return () => this.readers.delete(reader); }
  /** Resolves once the socket brought what an HTTP answer already confirmed. */
  seen(test) {
    if (test()) return Promise.resolve();
    return new Promise(resolve => {
      const done = () => { stop(); this.cancel(timer); resolve(); };
      const stop = this.read(() => { if (test()) done(); }), timer = this.schedule(done, SEEN_MS);
    });
  }
}

/** api.live for one module. `send` posts one command and answers the entry it left. */
export function createLive({ store, send, module, life, report = store.report }) {
  const check = (name, options = {}) => {
    life.check();
    if (typeof name !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$/.test(name))
      throw new ModuleError('invalid_data', 'A live name uses letters, numbers, dots, hyphens and underscores.');
    for (const key of Object.keys(options)) if (!WRITE_OPTIONS.has(key)) throw new ModuleError('invalid_data', `api.live has no option "${key}".`);
    return { ...options };
  };
  const command = (name, list, action, rest = {}) => send({ action, name, list, ...rest });
  // Writes of one name go out in the order they were asked for.
  const lines = new Map();
  const inOrder = (key, work) => {
    const next = (lines.get(key) ?? Promise.resolve()).then(work);
    lines.set(key, next.catch(() => {}));
    return next;
  };
  const watch = (handler, tell) => {
    life.check();
    if (typeof handler !== 'function') throw new ModuleError('invalid_data', 'onChange takes a function.');
    const run = value => { try { Promise.resolve(handler(value)).catch(report); } catch (error) { report(error); } };
    const look = tell(run), stop = store.read(look), unlink = life.link(stop);
    look();
    return () => { unlink(); stop(); };
  };
  const row = (name, list, id) => store.rows(module, name, list).find(entry => id === undefined || entry.id === id);
  const latest = async (name, list, id) => (await command(name, list, 'read')).find(entry => id === undefined || entry.id === id);
  /** The server may end an entry a moment before this page does. */
  const ending = entry => typeof entry?.expiresAt === 'number' && entry.expiresAt <= store.now() + ENDING_MS;
  /**
   * Applies `change` to the current value, reading it again when somebody was faster.
   * `base` goes with a write that creates the entry.
   */
  const rewrite = async (name, list, id, change, action, options, base = {}) => {
    let current = row(name, list, id);
    for (let attempt = 0; ; attempt++) {
      if (list && !current) current = await latest(name, list, id);
      if (list && !current) throw new ModuleError('not_found', 'The live item no longer exists.');
      const value = typeof change === 'function' ? await change(structuredClone(current?.value ?? null)) : change;
      try {
        const saved = await command(name, list, action, { ...(current ? {} : base), ...options, value, expectedRevision: current?.revision ?? null, ...(list ? { id } : {}) });
        await store.seen(() => { const seen = row(name, list, saved.id); return !!seen && seen.revision >= saved.revision; });
        return structuredClone(saved.value);
      } catch (error) {
        const again = typeof change === 'function';
        if (error?.code !== 'conflict' || attempt >= RETRIES || !(again || ending(current))) throw error;
        current = await latest(name, list, id);
        // A plain value follows one that ended, never one that somebody else wrote.
        if (!again && current) throw error;
      }
    }
  };
  const gone = ids => store.seen(() => ids.every(id => !store.entries.has(id)));

  return Object.freeze({
    value(name, defaults) {
      const base = check(name, defaults), key = `value:${name}`;
      const get = () => { life.check(); return structuredClone(row(name, false)?.value ?? null); };
      return Object.freeze({
        name, get,
        /** The audience and duration given here belong to this write; without them the entry keeps its own. */
        set: (value, options) => { const given = check(name, options); return inOrder(key, () => rewrite(name, false, undefined, value, 'set', given, base)); },
        update: (change, options) => { const given = check(name, options); return inOrder(key, () => rewrite(name, false, undefined, change, 'set', given, base)); },
        clear: () => { life.check(); return inOrder(key, async () => { const ids = store.rows(module, name, false).map(entry => entry.id); await command(name, false, 'clear'); await gone(ids); }); },
        onChange: handler => watch(handler, run => {
          let seen;
          return () => {
            const entry = row(name, false), mark = entry ? `${entry.id}:${entry.revision}` : '';
            if (!store.received || mark === seen) return;
            seen = mark;
            run(entry ? structuredClone(entry.value) : null);
          };
        }),
      });
    },
    list(name, defaults) {
      const base = check(name, defaults), key = `list:${name}`;
      const item = entry => {
        const value = structuredClone(entry.value);
        return value && typeof value === 'object' && !Array.isArray(value) ? { ...value, id: entry.id } : { id: entry.id, value };
      };
      const strip = value => { if (!value || typeof value !== 'object' || Array.isArray(value)) return value; const { id, ...rest } = value; return rest; };
      return Object.freeze({
        name,
        get items() { life.check(); return store.rows(module, name, true).map(item); },
        async add(value, options) {
          const given = { ...base, ...check(name, options) };
          const saved = await inOrder(key, () => command(name, true, 'add', { ...given, value: strip(value) }));
          await store.seen(() => store.entries.has(saved.id));
          return saved.id;
        },
        update: (id, change, options) => {
          const given = check(name, options);
          return inOrder(key, () => rewrite(name, true, id, typeof change === 'function' ? async value => strip(await change(value)) : strip(change), 'update', given));
        },
        remove: id => { life.check(); return inOrder(key, async () => { await command(name, true, 'remove', { id }); await gone([id]); }); },
        clear: () => { life.check(); return inOrder(key, async () => { const ids = store.rows(module, name, true).map(entry => entry.id); await command(name, true, 'clear'); await gone(ids); }); },
        onChange: handler => watch(handler, run => {
          let before;
          return () => {
            if (!store.received) return;
            const now = new Map(store.rows(module, name, true).map(entry => [entry.id, entry]));
            const added = [], changed = [], removed = [];
            for (const [id, entry] of now) {
              const old = before?.get(id);
              if (!old) added.push(item(entry)); else if (old.revision !== entry.revision) changed.push(item(entry));
            }
            for (const [id, entry] of before ?? []) if (!now.has(id)) removed.push(item(entry));
            const first = !before;
            before = now;
            if (first || added.length || changed.length || removed.length) run({ items: [...now.values()].map(item), added, changed, removed });
          };
        }),
      });
    },
    /** Marks a picture inside a live value: the server shows it to whoever receives the value. */
    image(source) {
      const [kind, id] = Object.entries(source ?? {})[0] ?? [];
      if (!['actor', 'token'].includes(kind) || typeof id !== 'string' || Object.keys(source).length !== 1)
        throw new ModuleError('invalid_data', 'api.live.image takes { actor: id } or { token: id }.');
      return { $image: { [kind]: id } };
    },
  });
}
