import { FRONTEND_CONTRACT } from './frontend-contract.js';
import { ModuleError } from './lifetime.js';

// What a module writes in addButton, addMenu and addSection, checked once and in one shape.
const { limits } = FRONTEND_CONTRACT.modules;
const AUDIENCES = new Set(['gm', 'player', 'everyone']);
const BUTTON = new Set(['label', 'run', 'icon', 'for', 'when', 'key', 'active', 'badge', 'danger', 'disabled']);
const invalid = message => { throw new ModuleError('invalid_data', message); };
const plain = value => !!value && typeof value === 'object' && !Array.isArray(value);

export function checkAudience(value, where) {
  if (!AUDIENCES.has(value)) invalid(`${where}: "for" takes gm, player or everyone.`);
  return value;
}

/** addButton('Label', run) or addButton({ label, run, ... }). */
export function readButton(where, first, second, extra = []) {
  const given = typeof first === 'string' ? { label: first, run: second } : first;
  if (!plain(given)) invalid(`${where} takes a label and a function, or an object.`);
  const known = new Set([...BUTTON, ...extra]);
  const spec = { for: 'gm', ...given };
  return checkButton(where, spec, known);
}

export function checkButton(where, spec, known = BUTTON) {
  for (const name of Object.keys(spec)) if (!known.has(name)) invalid(`${where} has no field "${name}".`);
  if (typeof spec.label !== 'string' || !spec.label.trim() || spec.label.length > 120) invalid(`${where} needs a label.`);
  if (typeof spec.run !== 'function' && !(known.has('tools') && spec.tools)) invalid(`${where} needs a run function.`);
  if (spec.when !== undefined && typeof spec.when !== 'function') invalid(`${where}: "when" is a function.`);
  checkAudience(spec.for, where);
  if (spec.badge != null && !['number', 'string'].includes(typeof spec.badge)) invalid(`${where}: "badge" is a number or a short text.`);
  if (spec.key !== undefined) spec.key = readKey(where, spec.key);
  return spec;
}

/** "Shift+F" in the form the table's shortcuts use. */
function readKey(where, value) {
  if (typeof value !== 'string') invalid(`${where}: "key" is a combination such as Shift+F.`);
  const parts = value.split('+').map(part => part.trim()), key = parts.pop()?.toUpperCase();
  const names = { ctrl: 'Control', control: 'Control', alt: 'Alt', shift: 'Shift', meta: 'Meta', cmd: 'Meta' };
  const held = parts.map(part => names[part.toLowerCase()]);
  if (!key || held.includes(undefined)) invalid(`${where}: "key" is a combination such as Shift+F.`);
  return [...['Control', 'Alt', 'Shift', 'Meta'].filter(name => held.includes(name)), key].join('+');
}

export function readTools(where, tools) {
  if (!Array.isArray(tools) || !tools.length || tools.length > limits.tools)
    throw new ModuleError(tools?.length > limits.tools ? 'limit' : 'invalid_data', `${where}: "tools" takes 1 to ${limits.tools} tools.`);
  const ids = new Set();
  return tools.map((tool, index) => {
    if (!plain(tool)) invalid(`${where}: a tool is an object.`);
    const known = new Set(['id', 'label', 'icon', 'run', 'disabled', 'active', 'badge', 'danger', 'style']);
    for (const name of Object.keys(tool)) if (!known.has(name)) invalid(`${where}: a tool has no field "${name}".`);
    const id = tool.id ?? String(index + 1);
    if (typeof id !== 'string' || !/^[A-Za-z0-9_-]{1,40}$/.test(id) || ids.has(id)) invalid(`${where}: each tool needs its own id.`);
    ids.add(id);
    if (typeof tool.label !== 'string' || !tool.label.trim()) invalid(`${where}: a tool needs a label.`);
    if (tool.run !== undefined && typeof tool.run !== 'function') invalid(`${where}: a tool's run is a function.`);
    return { ...tool, id };
  });
}

export function readSection(where, render, options = {}) {
  if (typeof render !== 'function' || !plain(options)) invalid(`${where} takes a function and options.`);
  for (const name of Object.keys(options)) if (!['title', 'position', 'for', 'types'].includes(name)) invalid(`${where} has no option "${name}".`);
  const { title, position = 'bottom', types } = options;
  if (title !== undefined && typeof title !== 'string') invalid(`${where}: "title" is a text.`);
  if (!['top', 'bottom'].includes(position)) invalid(`${where}: "position" is top or bottom.`);
  return { render, title, position, for: checkAudience(options.for ?? 'gm', where), types: readTypes(where, types) };
}

export function readTypes(where, value) {
  if (value === undefined) return undefined;
  const types = [value].flat();
  if (!types.length || types.some(type => typeof type !== 'string' || !type)) invalid(`${where}: "types" lists document types.`);
  return new Set(types);
}

export function readHandler(where, handler) {
  if (typeof handler !== 'function') invalid(`${where} takes a function.`);
  return handler;
}

/** One module's share of buttons and menu entries, over all areas or in one window. */
export class Quota {
  used = 0;
  take(where) {
    if (this.used >= limits.commands) throw new ModuleError('limit', `${where}: a module adds up to ${limits.commands} buttons and menu entries.`);
    this.used++;
  }
  free() { this.used--; }
}

/** Whether an entry marked `for` belongs to this member. A streamer never gets buttons. */
export function reaches(audience, role, controls = true) {
  if (role === 'streamer') return !controls && audience === 'everyone';
  return audience === 'everyone' || audience === role;
}
