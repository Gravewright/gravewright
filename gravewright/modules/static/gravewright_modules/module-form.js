import { ModuleError } from './lifetime.js';
import { make } from './elements.js';

const invalid = message => { throw new ModuleError('invalid_data', message); };
const TYPES = ['text', 'textarea', 'number', 'range', 'toggle', 'select', 'color', 'image', 'sound', 'actor', 'token'];
const NAMES = new Set(['id', 'type', 'label', 'required', 'min', 'max', 'step', 'default', 'options', 'placeholder']);
// What a field that lists something of the campaign reads, and the value it answers.
const SOURCES = {
  actor: api => api.actors.list().then(rows => rows.map(({ id, name }) => [id, name])),
  token: api => api.tokens.list().then(rows => rows.map(({ id, name }) => [id, name])),
  sound: api => api.audio.state().then(({ tracks }) => tracks.map(({ id, name }) => [id, name])),
  image: api => api.actors.list().then(rows => rows.filter(row => row.portraitUrl || row.tokenUrl).map(row => [row.id, row.name, row.portraitUrl || row.tokenUrl])),
};

export function checkFields(where, fields) {
  if (!Array.isArray(fields) || !fields.length || fields.length > 50) invalid(`${where}: "fields" takes 1 to 50 fields.`);
  const ids = new Set();
  for (const field of fields) {
    if (!field || typeof field !== 'object') invalid(`${where}: a field is an object.`);
    for (const name of Object.keys(field)) if (!NAMES.has(name)) invalid(`${where}: a field has no "${name}".`);
    if (typeof field.id !== 'string' || !field.id || ids.has(field.id)) invalid(`${where}: each field needs its own id.`);
    ids.add(field.id);
    if (!TYPES.includes(field.type)) invalid(`${where}: "${field.id}" has an unknown type.`);
    if (typeof field.label !== 'string' || !field.label.trim()) invalid(`${where}: "${field.id}" needs a label.`);
    if (field.type === 'select' && (!Array.isArray(field.options) || !field.options.length)) invalid(`${where}: "${field.id}" needs options.`);
  }
}

/** A form made of the VTT's own controls. `submit.run` receives the values by field id. */
export function createForm({ module, t, options = {} }) {
  const where = 'api.screen.form', { fields, submit, values = {} } = options;
  checkFields(where, fields);
  if (submit !== undefined && (typeof submit?.label !== 'string' || typeof submit.run !== 'function')) invalid(`${where}: "submit" takes a label and a run function.`);
  const form = make(document, 'form', { class: 'gw-module-form', novalidate: false, 'data-module': module.id });
  const error = make(document, 'p', { role: 'alert', hidden: true }), inputs = new Map();
  form.append(error);
  for (const field of fields) form.append(control(field, values[field.id] ?? field.default));

  function control(field, value) {
    const { id, type, label, required, min, max, step, placeholder } = field;
    const caption = make(document, 'span', {}, label), row = make(document, 'label', { class: `gw-module-form__field gw-module-form__field--${type}` });
    let input;
    if (type === 'textarea') input = make(document, 'textarea', { rows: '4', maxlength: max, placeholder });
    else if (type === 'select' || SOURCES[type]) input = make(document, 'select');
    else input = make(document, 'input', { type: { toggle: 'checkbox' }[type] ?? type, placeholder,
      ...(type === 'text' ? { maxlength: max } : ['number', 'range'].includes(type) ? { min, max, step: step ?? 'any' } : {}) });
    input.name = id; input.required = !!required && type !== 'toggle';
    if (type === 'toggle') { input.checked = !!value; row.append(input, caption); }
    else {
      row.append(caption, input);
      if (type === 'select') for (const option of field.options) input.add(typeof option === 'object' ? new Option(option.label, option.value) : new Option(option, option));
      if (SOURCES[type]) fill(field, input, value, row);
      else if (value !== undefined && value !== null) input.value = value;
      if (type === 'range') {
        const shown = make(document, 'output', {}, input.value);
        input.addEventListener('input', () => { shown.textContent = input.value; });
        row.append(shown);
      }
    }
    inputs.set(id, { field, input });
    return row;
  }
  function fill(field, input, value, row) {
    const chosen = field.type === 'image' ? value?.actor : value, pictures = new Map();
    input.add(new Option(t('None'), ''));
    const preview = field.type === 'image' && make(document, 'img', { alt: '', hidden: true });
    if (preview) row.append(preview);
    const show = () => { if (!preview) return; const url = pictures.get(input.value); preview.hidden = !url; if (url) preview.src = url; };
    input.addEventListener('change', show);
    SOURCES[field.type](module.api).then(rows => {
      const kept = input.value || chosen;
      for (const [id, name, picture] of rows) { input.add(new Option(name, id)); if (picture) pictures.set(id, picture); }
      if (kept) input.value = kept;
      show();
    }).catch(cause => { error.textContent = cause.message; error.hidden = false; });
  }
  const read = () => Object.fromEntries([...inputs].map(([id, { field: { type }, input }]) => [id,
    type === 'toggle' ? input.checked : ['number', 'range'].includes(type) ? input.value === '' ? null : Number(input.value)
      : type === 'image' ? input.value ? { actor: input.value } : null : SOURCES[type] ? input.value || null : input.value]));
  if (submit) {
    const button = make(document, 'button', { type: 'submit' }, submit.label);
    form.append(make(document, 'footer', {}, button));
    let busy = false;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (busy) return;
      busy = button.disabled = true; error.hidden = true;
      try { await submit.run(read()); }
      catch (cause) { error.textContent = String(cause?.message ?? cause); error.hidden = false; }
      finally { busy = button.disabled = false; }
    });
  } else form.addEventListener('submit', event => event.preventDefault());
  Object.defineProperty(form, 'values', { get: read });
  return form;
}
