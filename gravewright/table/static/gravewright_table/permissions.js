import { mountModal } from './modal.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
const root = () => document.querySelector('#table-workspace');
const translator = createTranslator(), text = key => translator.t(key);
const labels = () => ({none: text('None'), limited: text('Limited'), read: text('Observer'), owner: text('Owner'), inherit: text('Inherit from journal'), unchanged: text('No change'), default: text('Default')});

async function request(url, payload) {
  const csrf = payload ? await (await fetch('/__gravewright/csrf')).json() : null;
  const response = await fetch(url, payload ? {
    method: 'POST', credentials: 'same-origin',
    headers: {'Content-Type': 'application/json', [csrf.header || 'X-CSRF-Token']: csrf.token},
    body: JSON.stringify(payload),
  } : {credentials: 'same-origin'});
  const data = await response.json();
  if (!response.ok) throw Error(data.error || text('Could not save permissions.'));
  return data;
}

export async function openPermissions(kind, id, {onSave, nested = false} = {}) {
  const url = `/api/containers/${root().dataset.tableId}/ownership/${encodeURIComponent(kind)}/${encodeURIComponent(id)}`;
  const data = await request(url);
  const dialog = document.createElement('section');
  dialog.className = 'ownership-dialog';
  dialog.dataset.movable = '';
  dialog.dataset.windowKey = 'permissions:' + kind;
  dialog.setAttribute('role', 'dialog');
  dialog.setAttribute('aria-modal', 'true');
  dialog.tabIndex = -1;
  dialog.innerHTML = '<form><header data-move-handle><strong id="ownership-title"></strong><button type="button" data-close>×</button></header><label class="ownership-dialog__gm"><span></span><input type="checkbox" name="showGM"></label><div data-rows></div><p role="alert" hidden></p><footer><button type="button" data-reload hidden></button><button type="submit"></button></footer></form>';
  dialog.setAttribute('aria-labelledby', 'ownership-title');
  dialog.querySelector('strong').textContent = `${text('Permissions')}: ${data.title}`;
  const close = dialog.querySelector('[data-close]');
  close.setAttribute('aria-label', text('Close'));
  close.onclick = () => { if (!save.disabled) dialog.close(); };
  const gm = dialog.querySelector('.ownership-dialog__gm');
  gm.querySelector('span').textContent = text('Show game masters');
  gm.hidden = data.roles;
  gm.querySelector('input').onchange = event => dialog.querySelectorAll('[data-gm]').forEach(row => row.hidden = !event.target.checked);
  const host = dialog.querySelector('[data-rows]');
  const controls = new Map();
  const names = labels();
  function row(key, name, values, value, isGM = false) {
    const label = document.createElement('label');
    label.className = 'ownership-dialog__row';
    const caption = document.createElement('span');
    caption.textContent = name;
    const select = document.createElement('select');
    select.name = key;
    for (const v of values) select.add(new Option(names[v], v));
    select.value = values.includes(value) ? value : values[0];
    if (isGM) {
      label.dataset.gm = '';
      label.hidden = true;
      select.disabled = true;
      select.replaceChildren(new Option(text('Owner (always)'), 'owner'));
    } else controls.set(key, select);
    label.append(caption, select);
    host.append(label);
  }
  const choices = data.bulk ? ['unchanged', ...data.levels] : data.levels;
  row('default', text('All players'), choices, data.permissions.default);
  if (data.roles) {
    for (const [key, en] of [['player', 'Player'], ['streamer', 'Streamer']])
      row(key, text(en), ['default', ...choices], data.permissions[key] ?? (data.bulk ? 'unchanged' : 'default'));
  } else for (const m of data.members) {
    row(m.id, m.name, ['default', ...choices.filter(v => m.role !== 'streamer' || v !== 'owner')], data.permissions[m.id] ?? (data.bulk ? 'unchanged' : 'default'), m.role === 'gm');
  }
  const save = dialog.querySelector('[type=submit]');
  save.textContent = text('Save changes');
  const reload = dialog.querySelector('[data-reload]');
  reload.textContent = text('Reload permissions');
  reload.onclick = async () => {
    try { const replacement = await openPermissions(kind, id, {onSave, nested: true}); dialog.close(); replacement.focus(); }
    catch (error) { alert.textContent = text(error.message); }
  };
  const alert = dialog.querySelector('[role=alert]');
  dialog.querySelector('form').onsubmit = async event => {
    event.preventDefault();
    save.disabled = true;
    close.disabled = true;
    const permissions = {}, reset = [];
    for (const [key, select] of controls) {
      if (select.value !== 'default') permissions[key] = select.value;
      else if (data.bulk) { permissions[key] = 'unchanged'; reset.push(key); }
    }
    try {
      const result = await request(url, {version: data.version, permissions, reset});
      await onSave?.(result);
      window.dispatchEvent(new CustomEvent('gravewright:permissions-saved', {detail: {kind: data.kind, id: data.id}}));
      dialog.close();
    } catch (error) {
      alert.textContent = text(error.message);
      alert.hidden = false;
      reload.hidden = false;
    } finally { save.disabled = false; close.disabled = false; }
  };
  mountModal(dialog, {canClose: () => !save.disabled, nested});
  controls.get('default')?.focus();
  return dialog;
}

window.gravewrightPermissions = {open: openPermissions};
