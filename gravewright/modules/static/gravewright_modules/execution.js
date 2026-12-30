import { Lifetime, ModuleError } from './lifetime.js';

const terminal = new Set(['completed', 'cancelled', 'failed']);

/** Polling is only a wakeup: receipts and event cursors live on the server. */
function loop(life, work, report, interval = 1000) {
  let timer, stopped = false, firstResolve, firstReject;
  const ready = new Promise((resolve, reject) => { firstResolve = resolve; firstReject = reject; });
  const tick = async () => {
    if (stopped || life.signal.aborted) return;
    try { await work(); firstResolve(); }
    catch (error) {
      if (!stopped && !life.signal.aborted) {
        firstReject(error); report(error);
        if (['stale_context', 'permission_denied', 'not_found'].includes(error.code)) remove();
      }
    } finally {
      if (!stopped && !life.signal.aborted) timer = setTimeout(tick, interval);
    }
  };
  const remove = () => { stopped = true; clearTimeout(timer); firstReject(new ModuleError('cancelled')); unlink(); };
  const unlink = life.link(remove);
  ready.catch(() => {});
  void tick();
  return { ready, remove };
}

function delay(signal, duration = 1000) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(new ModuleError('cancelled')); return; }
    const end = () => { signal.removeEventListener('abort', cancel); resolve(); };
    const timer = setTimeout(end, duration);
    const cancel = () => { clearTimeout(timer); signal.removeEventListener('abort', cancel); reject(new ModuleError('cancelled')); };
    signal.addEventListener('abort', cancel, { once: true });
  });
}

export function createExecution({ send, life, report = console.error }) {
  const request = (surface, action, payload = {}, options = {}) => {
    life.check();
    return send(surface, action, payload, options);
  };
  const watch = work => {
    const child = new Lifetime(report), unlink = life.link(() => child.close());
    const following = loop(child, () => work(child.signal), report);
    return { ready: following.ready, remove() { following.remove(); unlink(); return child.close(); } };
  };
  const operations = Object.freeze({
    commit: (batch, options) => request('operations', 'commit', batch, options),
    get: id => request('operations', 'get', { id }),
    revert: (id, options) => request('operations', 'revert', { id }, options),
  });
  const events = Object.freeze({
    read: filter => request('events', 'read', filter),
    subscribe(filter, handler) {
      life.check();
      if (typeof handler !== 'function') throw new ModuleError('invalid_data');
      const query = structuredClone(filter ?? {});
      let cursor = query.cursor;
      const follow = watch(async signal => {
        let page;
        do {
          page = await request('events', 'read', { ...query, ...(cursor ? { cursor } : {}) }, { signal });
          if (signal.aborted) return;
          // A baseline is delivered in the same envelope as its consistent cursor.
          await handler(structuredClone(page));
          cursor = page.cursor;
        } while (page.hasMore && !signal.aborted);
      });
      return Object.freeze({ ...follow, get cursor() { return cursor; } });
    },
  });
  const registrations = new Map();
  const workflows = {
    start: (definition, options) => request('workflows', 'start', definition, options),
    get: id => request('workflows', 'get', { id }),
    list: (filter = {}) => request('workflows', 'list', filter),
    accept: (id, values, options) => request('workflows', 'accept', { ...values, id }, options),
    respond: (id, values, options) => request('workflows', 'respond', { ...values, id }, options),
    cancel: (id, values, options) => request('workflows', 'cancel', { ...values, id }, options),
    subscribe(id, handler) {
      life.check();
      if (typeof handler !== 'function') throw new ModuleError('invalid_data');
      let version;
      return Object.freeze(watch(async signal => {
        const value = await request('workflows', 'get', { id }, { signal });
        const next = JSON.stringify(value);
        if (next !== version && !signal.aborted) { await handler(value); version = next; }
      }));
    },
    register(name, handler) {
      life.check();
      if (typeof name !== 'string' || typeof handler !== 'function') throw new ModuleError('invalid_data');
      if (registrations.has(name)) throw new ModuleError('conflict');
      const child = new Lifetime(report), lease = crypto.randomUUID();
      const unlink = life.link(() => child.close());
      const executing = new Set();
      const work = async row => {
        executing.add(row.id);
        const runLife = new Lifetime(report), detach = child.link(() => runLife.close());
        let identity, heartbeat;
        const call = (action, payload = {}) => request('workflows', action, { ...payload, ...identity }, { signal: runLife.signal });
        try {
          const claimed = await request('workflows', 'claim', { id: row.id, lease }, { signal: runLife.signal });
          identity = { id: row.id, lease, generation: claimed.generation };
          heartbeat = loop(runLife, () => call('renew'), error => { report(error); void runLife.close(); }, 10000);
          const step = async (kind, stepId, data) => {
            while (true) {
              const answer = await call('step', { kind, stepId, data });
              if (answer.expired) throw new ModuleError('conflict');
              if (answer.completed) return answer.value;
              await delay(runLife.signal);
            }
          };
          const context = Object.freeze({
            id: row.id, input: structuredClone(claimed.input), checkpointValue: structuredClone(claimed.checkpoint),
            steps: structuredClone(claimed.steps), signal: runLife.signal,
            checkpoint: (id, data) => step('checkpoint', id, data),
            ask: (id, question) => step('ask', id, question),
            roll: (id, expression, payload = {}) => step('roll', id, { ...payload, expression }),
            commit: (id, batch) => step('commit', id, batch),
            publish: (id, publication) => step('publish', id, publication),
          });
          const result = await handler(context);
          await call('finish', { result: result ?? null });
        } catch (error) {
          if (!['conflict', 'permission_denied', 'stale_context', 'cancelled', 'unavailable'].includes(error?.code)) {
            report(error);
            if (identity && !runLife.signal.aborted) await call('fail').catch(report);
          }
        } finally {
          heartbeat?.remove(); detach(); await runLife.close(); executing.delete(row.id);
        }
      };
      const polling = loop(child, async () => {
        const rows = await request('workflows', 'list', { name }, { signal: child.signal });
        for (const row of rows) if (row.approved && row.canCoordinate && !terminal.has(row.state) && !executing.has(row.id) && !child.signal.aborted) void work(row);
      }, report);
      const remove = () => { registrations.delete(name); polling.remove(); unlink(); return child.close(); };
      registrations.set(name, remove);
      return Object.freeze({ remove });
    },
  };
  return Object.freeze({ events, operations, workflows: Object.freeze(workflows) });
}
