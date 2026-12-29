import { FRONTEND_CONTRACT } from './frontend-contract.js';
import { ModuleError } from './lifetime.js';

// The collections a module declares in its manifest. The server checks every record and
// decides who reads it; this side only gives each command its shape.
const { database: COMMANDS } = FRONTEND_CONTRACT.modules;
const OPTIONS = { insert: ['owner'], find: ['orderBy', 'limit', 'cursor'], update: ['ifVersion', 'owner'], remove: ['ifVersion'] };

function readOptions(where, options, known) {
  if (!options || typeof options !== 'object' || Array.isArray(options)) throw new ModuleError('invalid_data', `${where} takes its options in an object.`);
  const unknown = Object.keys(options).find(name => !known.includes(name));
  if (unknown) throw new ModuleError('invalid_data', `${where} has no option "${unknown}".`);
  // An option left undefined was not given.
  return Object.fromEntries(Object.entries(options).filter(([, value]) => value !== undefined));
}

/** The api.database of one module; `send` posts one command and answers its value. */
export function createDatabase({ send, life }) {
  const collections = new Map();
  function collection(name) {
    life.check();
    if (typeof name !== 'string' || !name) throw new ModuleError('invalid_data', 'api.database.collection takes the name of a collection.');
    const call = (action, fields, options = {}) => {
      life.check();
      return send({ action, collection: name, ...fields, ...readOptions(`collection.${action}`, options, OPTIONS[action] ?? []) });
    };
    const commands = {
      insert: (data, options) => call('insert', { data }, options),
      get: id => call('get', { id }),
      find: (filter, options) => call('find', filter ? { filter } : {}, options),
      count: filter => call('count', filter ? { filter } : {}),
      update: (id, patch, options) => call('update', { id, patch }, options),
      remove: async (id, options) => { await call('remove', { id }, options); },
    };
    const known = Object.fromEntries(COMMANDS.map(command => [command, async (...given) => commands[command](...given)]));
    if (!collections.has(name)) collections.set(name, Object.freeze({ name, ...known }));
    return collections.get(name);
  }
  return Object.freeze({ collection });
}
