/** The window that the map tools share. */
export function node(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith('on')) element.addEventListener(name.slice(2), value);
    else if (name === 'value') element.value = value;
    else element.setAttribute(name, value === true ? '' : value);
  }
  element.append(...children.filter(child => child !== null && child !== undefined && child !== false));
  return element;
}
export const icon = name => document.getElementById('map-hex-icons').content.querySelector(`[data-hex-icon=${name}]`).firstElementChild.cloneNode(true);

/** A travel cost: a number, or the stop sign for what cannot be crossed (zero). */
export function costInput(value, change, { name, empty = '', label, blocked: title }) {
  const closed = value === 0;
  const input = node('input', { type: 'number', name, 'aria-label': label, min: .1, max: 100, step: 'any', placeholder: empty, disabled: closed,
    value: closed ? '' : value ?? '', onchange: event => {
      const next = event.target.value === '' ? null : Number(event.target.value);
      if (next !== null || empty) change(next); else event.target.value = value;
    } });
  return node('div', { class: 'hex-panel__row' }, input,
    node('button', { type: 'button', class: 'hex-panel__icon', title, 'aria-label': title, 'aria-pressed': String(closed), 'data-closed': name,
      onclick: () => change(closed ? empty ? null : 1 : 0) }, icon('Prohibit')));
}

/** A roll table and its chance in percent. ``unset`` names where they come from when empty. */
export function encounterInput(row, tables, change, { name, t, unset, own = true }) {
  const table = node('select', { name: `${name}-table`, 'aria-label': t('Encounter table'), onchange: event => change({ table: event.target.value || null }) },
    new Option(unset, ''), ...tables.map(({ id, title }) => new Option(title, id)));
  table.value = row.table ?? '';
  return node('div', { class: 'hex-panel__row hex-encounter' }, table,
    node('label', { title: t('Encounter chance') }, node('input', { type: 'number', name: `${name}-chance`, 'aria-label': t('Encounter chance'), min: 0, max: 100, value: row.chance ?? '',
      onchange: event => {
        if (event.target.value === '' && !own) event.target.value = row.chance;
        else change({ chance: event.target.value === '' ? null : Number(event.target.value) });
      } }), '%'));
}

/** ``render(body)`` fills the window; new data waits while a field has the focus. */
export function createWindow({ id, title, symbol, height, translator, detachWindow, render, closed }) {
  const { t } = translator;
  let panel, body, popup, dirty = false, typed = false;
  const alert = () => panel?.querySelector('[role=alert]');
  const editing = () => {
    const active = panel?.ownerDocument.activeElement;
    // A number that only has the focus can be drawn again; text would lose its caret.
    return Boolean(active && body.contains(active) && active.matches(typed ? 'input:not([type=range],[type=checkbox]),textarea' : 'input:not([type=range],[type=checkbox],[type=number]),textarea'));
  };
  function draw(...args) {
    if (!panel) return;
    dirty = false;
    // A switch keeps the focus although its answer draws the window again.
    const active = panel.ownerDocument.activeElement, within = body.contains(active), held = within && active.name;
    body.replaceChildren();
    render(body, ...args);
    if (within && body.contains(active)) active.focus({ preventScroll: true });
    else if (held) body.querySelector(`[name="${held}"]`)?.focus();
  }
  function close() {
    if (!panel) return;
    popup?.close(); popup = undefined;
    panel.remove(); panel = body = undefined;
    closed?.();
  }
  function open(...args) {
    if (!panel) {
      panel = document.getElementById('map-hexes').content.firstElementChild.cloneNode(true);
      panel.setAttribute('aria-label', title);
      panel.querySelector('.game-panel__title').replaceChildren(icon(symbol), node('span', {}, title));
      body = panel.querySelector('[data-hexes-body]');
      panel.querySelector('[data-hexes-action=close]').onclick = close;
      panel.querySelector('[data-hexes-action=minimize]').onclick = () => panel.classList.toggle('game-panel--minimized');
      panel.querySelector('[data-hexes-action=detach]').onclick = () => {
        if (popup && !popup.closed) { popup.focus(); return; }
        popup = detachWindow(panel, id, title, { width: 360, height });
      };
      body.addEventListener('focusin', () => { typed = false; });
      body.addEventListener('input', () => { typed = true; });
      body.addEventListener('focusout', () => queueMicrotask(() => { if (dirty && !editing()) draw(); }));
      document.querySelector('#table-workspace').append(panel);
    }
    draw(...args);
  }
  const button = (label, onclick, attributes = {}, name) => node('button', { type: 'button', onclick, ...attributes }, name && icon(name), t(label));
  return {
    open, close, draw, editing,
    get body() { return body; },
    refresh() { if (editing()) dirty = true; else draw(); },
    fail(error) {
      if (!panel || error?.name === 'AbortError') return;
      alert().textContent = t(error.message); alert().hidden = false;
    },
    clear() { if (panel) alert().hidden = true; },
    button,
    small: (label, name, onclick, attributes = {}) => node('button', { type: 'button', class: 'hex-panel__icon', title: t(label), 'aria-label': t(label), onclick, ...attributes }, icon(name)),
    field: (label, input) => node('label', { class: 'hex-panel__field' }, node('span', {}, t(label)), input),
    heading: (label, ...actions) => node('div', { class: 'hex-panel__heading' }, node('strong', {}, t(label)), ...actions),
    check: (label, name, value, change) => node('label', { class: 'hex-panel__check' },
      node('input', { type: 'checkbox', name, checked: value, onchange: event => change(event.target.checked) }), node('span', {}, t(label))),
  };
}
