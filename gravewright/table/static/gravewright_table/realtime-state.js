// Transport bookkeeping stays separate from the public native and SDK payloads.
export function createCommandRecovery({send, fail, schedule = setTimeout, cancel = clearTimeout}) {
  const commands = new Map();
  function complete(requestId) {
    const command = commands.get(requestId);
    if (!command) return;
    cancel(command.deadline);
    cancel(command.retryTimer);
    commands.delete(requestId);
  }
  return {
    sent(type, payload) {
      if (!payload.requestId || commands.has(payload.requestId)) return;
      const command = {type, payload, attempts: 0};
      command.deadline = schedule(() => fail(), 45000);
      commands.set(payload.requestId, command);
    },
    retry(requestId) {
      const command = commands.get(requestId);
      if (!command) return false;
      if (command.retryTimer !== undefined) return true;
      const delay = Math.min(1000 * 2 ** command.attempts++, 8000);
      command.retryTimer = schedule(() => {
        command.retryTimer = undefined;
        if (commands.has(requestId)) send(command.type, command.payload);
      }, delay);
      return true;
    },
    complete,
    clear() {
      for (const requestId of commands.keys()) complete(requestId);
    },
  };
}

// A message larger than one WebSocket frame arrives as ordered `frame.part` frames
// (consumers.py MAX_FRAME_BYTES). Other messages may arrive between its parts; the
// joined text is handled as the original message once its last part arrives.
export function createFrameAssembler({limit = 16 * 1024 * 1024, concurrent = 4} = {}) {
  const messages = new Map();
  return {
    clear() { messages.clear(); },
    add(part) {
      const {id, index, count, data} = part || {};
      if (typeof id !== 'string' || typeof data !== 'string' || !Number.isInteger(index)
          || !Number.isInteger(count) || index < 0 || index >= count) return null;
      let message = messages.get(id);
      if (!message) {
        if (index !== 0) return null;
        if (messages.size >= concurrent) messages.delete(messages.keys().next().value);
        message = {count, parts: [], size: 0};
        messages.set(id, message);
      }
      message.size += data.length;
      if (count !== message.count || index !== message.parts.length || message.size > limit) {
        messages.delete(id);
        return null;
      }
      message.parts.push(data);
      if (message.parts.length < count) return null;
      messages.delete(id);
      return message.parts.join('');
    },
  };
}

// The newest copy of each cached resource projection (consumers.py CACHED_RESOURCES),
// kept in `storage` between visits under `scope`. `resources.sync` names the digest
// of that copy; the server then answers `unchanged` instead of sending it again.
// Consumers receive the same payload either way, without the digest.
export function createResourceCache(storage, scope) {
  const copies = new Map(), loads = new Map();
  return {
    load(module) {
      if (!loads.has(module)) loads.set(module, Promise.resolve()
        .then(() => storage?.get(scope + module))
        .then(record => {
          if (!copies.has(module) && typeof record?.digest === 'string' && record.state && typeof record.state === 'object')
            copies.set(module, {digest: record.digest, state: record.state});
        })
        .catch(() => {}));
      return loads.get(module);
    },
    digest: module => copies.get(module)?.digest,
    // The complete payload, or null when an `unchanged` answer names a copy this page lacks.
    receive(payload) {
      const {digest, unchanged, ...rest} = payload;
      if (unchanged) {
        const copy = copies.get(payload.module);
        if (copy?.digest !== digest) {
          copies.delete(payload.module);
          return null;
        }
        return {...rest, state: structuredClone(copy.state)};
      }
      if (typeof digest === 'string' && !rest.unavailable) {
        // Consumers may change the delivered state; keep a private copy.
        const state = structuredClone(rest.state);
        copies.set(payload.module, {digest, state});
        Promise.resolve().then(() => storage?.set(scope + payload.module, {digest, state})).catch(() => {});
      }
      return rest;
    },
  };
}

export function createProjectionState() {
  const states = new Map();
  // Complete projections of the current subscriptions, by domain and scene. A subscription
  // waits for its first whole answer here, so what an earlier one left is never read.
  const held = new Map();
  let revision = 0;
  function hold(domain, sceneId, state, whole) {
    const key = `${domain}:${sceneId}`;
    if (state && (whole || held.has(key))) held.set(key, {state, revision: ++revision});
    else held.delete(key);
  }
  function merge(key, payload) {
    if (!payload.delta) {
      states.set(key, structuredClone(payload));
      return payload;
    }
    const previous = states.get(key);
    if (!previous) return null;
    const {delta, upserts = {}, removes = {}, order = {}, unset = [], ...metadata} = payload;
    // The merge replaces collection arrays and top-level fields; it never edits
    // cached rows. Keep one private copy before exposing the complete result.
    const result = {...previous, ...metadata};
    for (const field of unset) delete result[field];
    for (const field of new Set([...Object.keys(upserts), ...Object.keys(removes), ...Object.keys(order)])) {
      const rows = new Map((previous[field] || []).map(row => [String(row.id), row]));
      for (const id of removes[field] || []) rows.delete(String(id));
      for (const row of upserts[field] || []) rows.set(String(row.id), row);
      if (order[field]) {
        const ids = order[field].map(String);
        if (ids.length !== rows.size || new Set(ids).size !== rows.size || ids.some(id => !rows.has(id))) {
          states.delete(key);
          return null;
        }
        result[field] = ids.map(id => rows.get(id));
      } else result[field] = [...rows.values()];
    }
    states.set(key, structuredClone(result));
    return result;
  }
  return {
    clear() { states.clear(); held.clear(); },
    // The page asked again for this domain: its next whole answer is the current one.
    awaiting(domain) {
      for (const key of held.keys()) if (key.startsWith(domain + ':')) held.delete(key);
    },
    // This member's newest delivered state for a scene, or undefined without a current one.
    read(domain, sceneId) {
      const entry = held.get(`${domain}:${sceneId}`);
      if (!entry) return undefined;
      const {teleports, ...state} = entry.state; // A transport marker for the board, not state.
      return {state: structuredClone(state), revision: entry.revision};
    },
    forgetResource(module) {
      for (const key of states.keys()) {
        if (key.startsWith(`resources.state:${module}:`)) states.delete(key);
      }
    },
    receive(type, payload) {
      if (type === 'resources.state' && payload.module === 'audio') {
        const key = `${type}:audio:${payload.sceneId}`;
        if (payload.unavailable) {
          states.delete(key);
          return payload;
        }
        const state = merge(key, payload.state);
        return state ? {...payload, state} : null;
      }
      if (type === 'resources.state' && payload.module === 'combat')
        hold('combat', payload.sceneId, payload.unavailable ? null : structuredClone(payload.state), true);
      if (type === 'live.state') return merge(type, payload);
      if (!['tokens.state', 'maps.layers'].includes(type)) return payload;
      const domain = type === 'tokens.state' ? 'tokens' : type, sceneId = type === 'tokens.state' ? payload.mapId : payload.sceneId;
      const key = `${type}:${sceneId}`, state = merge(key, payload);
      hold(domain, sceneId, state && states.get(key), !payload.delta);
      return state;
    },
  };
}
