/** The window of the map tools: regions and what is written on a cell. */
import { openFormModal } from '/static/gravewright_table/form-modal.js';
import { openReference, pickReference } from '/static/gravewright_table/references.js';
import { cellOf, encode, keyOf, pointValues } from './model.js';

const COLORS = ['#c98b4c', '#6f9ad3', '#79b06a', '#b36fc0', '#d0c05a', '#c96565', '#5fb3ad', '#9a8f80'];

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
const icon = name => document.getElementById('map-hex-icons').content.querySelector(`[data-hex-icon=${name}]`).firstElementChild.cloneNode(true);

export function createHexPanel(ctx) {
  const { map, t, options, selection, run, set } = ctx;
  let panel, body, popup, dirty = false, modal, lifetime = new AbortController();
  const button = (label, onclick, attributes = {}, symbol) => node('button', { type: 'button', onclick, ...attributes }, symbol && icon(symbol), t(label));
  const small = (label, symbol, onclick, attributes = {}) => node('button', { type: 'button', class: 'hex-panel__icon', title: t(label), 'aria-label': t(label), onclick, ...attributes }, icon(symbol));
  const field = (label, input) => node('label', { class: 'hex-panel__field' }, node('span', {}, t(label)), input);
  const heading = (label, ...actions) => node('div', { class: 'hex-panel__heading' }, node('strong', {}, t(label)), ...actions);
  const act = action => () => Promise.resolve().then(action).catch(fail);

  function fail(error) {
    if (!panel || error?.name === 'AbortError') return;
    const alert = panel.querySelector('[role=alert]');
    alert.textContent = ctx.translator.t(error.message); alert.hidden = false;
  }
  function clear() { const alert = panel?.querySelector('[role=alert]'); if (alert) alert.hidden = true; }
  const editing = () => {
    const active = panel?.ownerDocument.activeElement;
    return Boolean(active && body?.contains(active) && active.matches('input:not([type=range],[type=checkbox]),textarea'));
  };

  function mount() {
    if (panel) return;
    panel = document.getElementById('map-hexes').content.firstElementChild.cloneNode(true);
    body = panel.querySelector('[data-hexes-body]');
    panel.querySelector('[data-hexes-action=close]').onclick = close;
    panel.querySelector('[data-hexes-action=minimize]').onclick = () => panel.classList.toggle('game-panel--minimized');
    panel.querySelector('[data-hexes-action=detach]').onclick = () => {
      if (popup && !popup.closed) { popup.focus(); return; }
      popup = ctx.detachWindow(panel, 'map-hexes', t('Map contents'), { width: 360, height: 640 });
    };
    body.addEventListener('focusout', () => queueMicrotask(() => { if (dirty && !editing()) render(); }));
    document.querySelector('#table-workspace').append(panel);
  }
  function close() {
    if (!panel) return;
    lifetime.abort();
    popup?.close(); popup = undefined;
    panel.remove(); panel = body = undefined;
  }
  function show({ point = false } = {}) {
    if (!ctx.tool) return;
    mount();
    render({ point });
  }
  function render({ point = false } = {}) {
    if (!panel) return;
    dirty = false;
    // A switch keeps the focus although its answer draws the panel again.
    const active = panel.ownerDocument.activeElement, held = body.contains(active) && active.name;
    lifetime.abort(); lifetime = new AbortController();
    body.replaceChildren();
    if (!ctx.state) return;
    if (ctx.tool === 'explore') {
      body.append(...explore());
      if (held) body.querySelector(`[name="${held}"]`)?.focus();
    }
    else if (ctx.tool === 'region') body.append(...regions());
    else body.append(...contents(point));
  }
  /** New data waits while a field has the focus, so typing is never interrupted. */
  function refresh() { if (editing()) dirty = true; else render(); }

  function slider(label, name, min, max, step, value, shown) {
    const output = node('output', {}, shown(value));
    return node('label', { class: 'hex-panel__slider' }, node('span', {}, t(label), output),
      node('input', { type: 'range', name, min, max, step, value, oninput: event => {
        const next = Number(event.target.value);
        output.value = shown(next); set({ [name]: next });
      } }));
  }
  const brushSize = () => slider('Brush size', 'size', 1, ctx.MAX_BRUSH, 1, options.size, value => String(value));
  /** Whether players read a name on explored cells; it only matters while the map is explored. */
  const showing = (shown, toggle) => ctx.exploration.enabled && small('Show name to players', shown ? 'Eye' : 'EyeSlash', toggle, { 'aria-pressed': String(shown), 'data-shown': true });

  // Exploration

  function explore() {
    const { enabled, moving, sight } = ctx.exploration;
    const change = values => run('exploration', values).catch(() => render());
    const check = (label, name, value) => node('label', { class: 'hex-panel__check' },
      node('input', { type: 'checkbox', name, checked: value, onchange: event => change({ [name]: event.target.checked }) }), node('span', {}, t(label)));
    if (!enabled) return [check('Explore this map', 'enabled', false)];
    const mode = node('div', { class: 'hex-panel__row', role: 'group', 'aria-label': t('Mark as') },
      ...[['explored', 'Explored'], ['sighted', 'Sighted'], ['unknown', 'Unknown']].map(([value, label]) =>
        button(label, () => { set({ mark: value }); render(); }, { 'aria-pressed': String(options.mark === value), 'data-mark': value })));
    const output = node('output', {}, String(sight));
    const range = node('label', { class: 'hex-panel__slider' }, node('span', {}, t('Sight range in cells'), output),
      node('input', { type: 'range', name: 'sight', min: 0, max: 10, step: 1, value: sight, disabled: !moving,
        oninput: event => { output.value = event.target.value; }, onchange: event => change({ sight: Number(event.target.value) }) }));
    const whole = (label, state) => button(label, twice(() => run('explore', { state, all: true })), { 'data-whole': state });
    return [
      check('Explore this map', 'enabled', true), check('Players explore as they move', 'moving', moving), range,
      heading('Mark cells'), mode, brushSize(),
      heading('Whole map'), node('div', { class: 'hex-panel__row' }, whole('Explore all', 'explored'), whole('Hide all', 'unknown')),
    ];
  }

  // Regions

  function regions() {
    const list = node('div', { class: 'hex-regions', role: 'group', 'aria-label': t('Regions') });
    const pick = id => { set({ regionId: id, removing: false }); render(); };
    list.append(node('button', { type: 'button', 'aria-pressed': String(!options.regionId), onclick: () => pick(null) }, icon('Plus'), t('New region')));
    for (const row of [...ctx.state.regions.values()].sort((a, b) => a.name.localeCompare(b.name))) {
      const dot = node('i', { 'aria-hidden': 'true' }); dot.style.backgroundColor = row.color;
      list.append(node('button', { type: 'button', 'data-region': row.id, 'aria-pressed': String(row.id === options.regionId), onclick: () => pick(row.id) },
        dot, node('span', { translate: 'no' }, row.name)));
    }
    const row = ctx.state.regions.get(options.regionId);
    const mode = row && node('div', { class: 'hex-panel__row', role: 'group', 'aria-label': t('Mode') },
      ...[[false, 'Add cells'], [true, 'Remove cells']].map(([value, label]) => button(label, () => { set({ removing: value }); render(); },
        { 'aria-pressed': String(options.removing === value) })));
    return [brushSize(), list, mode, ...(row ? regionForm(row) : [])].filter(Boolean);
  }
  function newRegion(keys) {
    modal = openFormModal(t('New region'), [
      { name: 'name', label: t('Name'), required: true },
      { name: 'color', label: t('Color'), type: 'color', value: COLORS[ctx.state.regions.size % COLORS.length] },
    ], async form => {
      const result = await run('region-create', { name: form.elements.name.value, color: form.elements.color.value, cells: encode(keys) }, { reload: true });
      if (ctx.tool === 'region') set({ regionId: result.region.id });
    }, { key: 'hex-region' });
    modal.querySelector('[name=name]').maxLength = 120;
  }
  function regionForm(row) {
    const save = values => run('region-update', { regionId: row.id, version: row.version, ...values }).then(({ region }) => {
      Object.assign(row, { version: region.version, name: region.name, color: region.color, notes: region.notes, shown: region.shown });
      ctx.redraw();
    });
    const change = name => event => act(() => save({ [name]: event.target.value }))();
    return [
      heading('Region', small('Delete region', 'Trash', confirm(() => run('region-delete', { regionId: row.id, version: row.version }, { reload: true })))),
      node('div', { class: 'hex-panel__pair' },
        field('Name', node('div', { class: 'hex-panel__row' }, node('input', { name: 'region-name', maxlength: 120, value: row.name, onchange: change('name') }),
          showing(row.shown, act(() => save({ shown: !row.shown }).then(render))))),
        field('Color', node('input', { type: 'color', name: 'region-color', value: row.color, onchange: change('color') }))),
      field('Notes', node('textarea', { name: 'region-notes', rows: 3, maxlength: 20000, value: row.notes, onchange: change('notes') })),
      mapRow(row.layerId, { regionId: row.id }, row.name),
    ];
  }
  /** The first press asks, the second one acts. */
  function twice(action, question = 'Confirm?') {
    return event => {
      const target = event.currentTarget, before = [...target.childNodes];
      const restore = () => { delete target.dataset.confirm; target.replaceChildren(...before); };
      if ('confirm' in target.dataset) { target.blur(); act(action)(); return; }
      target.dataset.confirm = ''; target.replaceChildren(t(question));
      target.addEventListener('blur', restore, { once: true });
    };
  }
  const confirm = action => twice(action, 'Delete?');

  // Maps

  function mapRow(sceneId, link, name) {
    const scene = ctx.scenes().find(row => row.id === sceneId);
    return node('div', { class: 'hex-panel__map' }, scene
      ? node('button', { type: 'button', class: 'hex-panel__open', 'data-open-map': scene.id, onclick: () => ctx.open(scene.id) }, icon('Stack'), node('span', { translate: 'no' }, scene.name))
      : button('Add map', () => chooseMap(link, name), { 'data-add-map': true }, 'Stack'),
    scene && small('Choose another map', 'PencilSimple', () => chooseMap(link, name, scene.id)),
    scene && small('Remove the link', 'X', act(() => run('link', { ...link, sceneId: null }, { reload: true }))));
  }
  function chooseMap(link, name, selected = '') {
    const others = ctx.scenes().filter(row => row.id !== map.id);
    const create = () => { modal?.close?.(); window.gravewrightMaps.createLayer(map.id, { name, opener: link }); };
    if (!others.length) { create(); return; }
    modal = openFormModal(t('Choose a map'), [
      { name: 'scene', label: t('Map'), required: true, value: selected, options: [{ label: '', value: '' }, ...others.map(row => ({ label: row.name, value: row.id }))] },
    ], form => run('link', { ...link, sceneId: form.elements.scene.value }, { reload: true }), { key: 'hex-map', submitLabel: t('Choose') });
    modal.querySelector('footer').prepend(button('Create map', create, { 'data-create-map': true }));
  }

  // Cells

  function contents(focusPoint) {
    if (!selection.size) return [node('p', { class: 'hex-panel__empty' }, t('No cell selected.'))];
    const [key] = selection, { state } = ctx, { q, r } = cellOf(key), region = state.regionAt.get(key);
    const change = event => {
      const { value } = event.target;
      if (value === '+') { newRegion([key]); render(); return; }
      run('region-cells', value ? { regionId: value, add: encode([key]) } : { regionId: region, remove: encode([key]) }, { reload: true }).catch(() => render());
    };
    const regionInput = node('select', { name: 'region', onchange: change }, new Option(t('No region'), ''),
      ...[...state.regions.values()].map(row => new Option(row.name, row.id)), new Option(t('New region…'), '+'));
    regionInput.value = region ?? '';
    const row = state.regions.get(region);
    return [
      node('p', { class: 'hex-panel__title' }, t('Cell {q}, {r}', { q, r })),
      ...place(key, focusPoint),
      field('Region', regionInput),
      ...(row ? regionForm(row) : []),
    ];
  }
  function place(key, focusPoint) {
    const { state } = ctx, saved = state.places.get(key), { q, r } = cellOf(key);
    const draft = { version: saved?.version ?? 0, name: saved?.name ?? '', notes: saved?.notes ?? '', shown: saved?.shown ?? false, points: structuredClone(saved?.points ?? []) };
    const points = node('div', { class: 'hex-points' });
    /** A point needs a name before it can be saved. */
    const save = act(async () => {
      const { place: result } = await run('place-save', { q, r, version: draft.version, name: draft.name, notes: draft.notes, shown: draft.shown,
        points: draft.points.filter(point => point.name.trim()).map(pointValues) });
      if (result) { state.places.set(keyOf({ q, r }), result); draft.version = result.version; } else { state.places.delete(key); draft.version = 0; }
      const unnamed = draft.points.filter(point => !point.name.trim());
      draft.points = [...structuredClone(result?.points ?? []), ...unnamed];
      ctx.redraw(); list();
    });
    function list(focus) {
      const focused = points.contains(points.ownerDocument.activeElement) ? points.ownerDocument.activeElement.dataset.point : undefined;
      points.replaceChildren(...draft.points.map((point, index) => node('div', { class: 'hex-points__point' },
        node('div', { class: 'hex-panel__row' }, icon('MapPin'),
          node('input', { 'aria-label': t('Name'), placeholder: t('Name'), maxlength: 120, value: point.name, 'data-point': index, onchange: event => {
            point.name = event.target.value;
            if (point.name.trim() || point.id) save();
          } }),
          point.id && showing(point.shown, () => { point.shown = !point.shown; save(); }),
          small('Delete point of interest', 'Trash', () => { draft.points.splice(index, 1); list(); if (point.id) save(); })),
        point.id && node('div', { class: 'hex-panel__row' }, mapRow(point.sceneId, { q, r, pointId: point.id }, point.name),
          node('div', { class: 'hex-panel__map' }, point.journalId
            ? node('button', { type: 'button', class: 'hex-panel__open', onclick: () => openReference({ type: 'journal', id: point.journalId, pageId: point.pageId }) }, icon('Notebook'), node('span', { translate: 'no' }, point.journalLabel))
            : button('Add journal', () => journal(point), { 'data-add-journal': true }, 'Notebook'),
          point.journalId && small('Remove the link', 'X', () => { point.journalId = null; point.pageId = ''; save(); }))))));
      const wanted = focus ?? focused;
      if (wanted !== undefined) points.querySelector(`[data-point="${wanted}"]`)?.focus();
    }
    function journal(point) {
      const signal = lifetime.signal;
      pickReference(async reference => {
        if (reference.type !== 'journal') throw Error(t('Choose a journal or a quest.'));
        point.journalId = reference.id; point.pageId = reference.pageId || '';
        await save();
      }, { signal });
    }
    const add = () => { if (draft.points.every(point => point.name.trim())) draft.points.push({ name: '' }); list(draft.points.length - 1); };
    list();
    if (focusPoint) queueMicrotask(add);
    const show = event => {
      draft.shown = !draft.shown; save();
      event.currentTarget.setAttribute('aria-pressed', String(draft.shown)); event.currentTarget.replaceChildren(icon(draft.shown ? 'Eye' : 'EyeSlash'));
    };
    return [
      field('Name', node('div', { class: 'hex-panel__row' },
        node('input', { name: 'hex-name', maxlength: 120, value: draft.name, onchange: event => { draft.name = event.target.value; save(); } }), showing(draft.shown, show))),
      field('GM notes', node('textarea', { name: 'hex-notes', rows: 4, maxlength: 20000, value: draft.notes, onchange: event => { draft.notes = event.target.value; save(); } })),
      heading('Points of interest', small('Add point of interest', 'Plus', add)), points,
    ];
  }

  return { show, close, refresh, fail, clear, newRegion,
    options() {
      const input = body?.querySelector('input[name=size]');
      if (input && Number(input.value) !== options.size) { input.value = options.size; input.dispatchEvent(new Event('input')); }
    },
    scenes() { if (panel && ctx.tool && !editing()) render(); },
    destroy() { modal?.close?.(); close(); } };
}
