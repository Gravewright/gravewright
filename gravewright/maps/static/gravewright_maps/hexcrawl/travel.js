/** The party's journey: players draw a route, the GM decides, and the log tells it. */
import { effect, getPath, mergePatch } from '/static/gravewright_web/vendor/datastar-1.0.3.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { confirmRemoval } from '/static/gravewright_table/form-modal.js';
import { detachWindow } from '/static/gravewright_table/window-controls.js';
import { cellUnder, decode, gridOf, inside, keyOf, middle, outline } from './model.js';
import { projector, shape } from './labels.js';
import { findRoute, MAX_ROUTE, measure, readCosts, rounded } from './travel-model.js';
import { costInput, createWindow, encounterInput, icon, node } from './window.js';

const KINDS = { water: 'Water', beach: 'Beach', plains: 'Plains', woods: 'Woods', desert: 'Desert', swamp: 'Swamp', hills: 'Hills', mountains: 'Mountains', snow: 'Snow' };

export function travelWorkspace(surface, board, map, gm) {
  const translator = createTranslator(), t = translator.t, scope = new AbortController(), { signal } = scope;
  const column = document.querySelector('[data-hex-tools]'), tool = column?.querySelector('[data-hex-tool=travel]');
  const lines = shape('svg', { class: 'hex-labels travel-lines' }), area = shape('svg', { class: 'hex-area' });
  const past = shape('g', { class: 'travel-past' }), waiting = shape('g', { class: 'travel-waiting' }), drawn = shape('g', { class: 'travel-draft' });
  const here = shape('path', { class: 'hex-area__chosen' }), cursor = shape('path', { class: 'hex-area__cursor' });
  lines.append(past, waiting, drawn); area.append(here, cursor); surface.append(lines, area);
  area.style.display = 'none';
  // What the board says, and what the server answered about it.
  let summary = { enabled: false }, state, costs = new Map(), known, grid = gridOf(map), received, active = false, closed = false;
  // The legs of the route being drawn; each one starts where the one before it ends.
  let legs = [], met = [], entry, loading, frame = 0, pending = 0, queue = Promise.resolve(), configuring = false;

  const party = () => state?.cell && { q: state.cell[0], r: state.cell[1] };
  const draft = () => legs.flatMap((leg, index) => index ? leg.slice(1) : leg);
  const stored = () => state?.route?.cells.map(([q, r]) => ({ q, r }));
  const take = route => measure(route, costs, { pace: state.pace, turns: state.turns, known, turn: state.spent });

  async function load() {
    loading?.abort();
    const request = loading = new AbortController();
    try {
      const response = await fetch(`/api/maps/${map.id}/travel`, { cache: 'no-store', signal: request.signal });
      if (!response.ok) throw Error('Could not load the journey.');
      const value = await response.json();
      if (closed || request.signal.aborted) return;
      if (String(value.cell) !== String(state?.cell)) legs = [];
      state = value.enabled ? value : undefined;
      costs = readCosts(state?.costs ?? []); known = state?.known ? new Set(decode(state.known)) : undefined;
      if (!state?.log.some(row => row.id === entry)) entry = undefined;
      tool?.toggleAttribute('data-waiting', Boolean(gm && state?.route?.player));
      draw(); panel.refresh();
    } catch (error) { if (error.name !== 'AbortError') panel.fail(error); }
  }
  /** Send one operation after the ones before it. Pressing twice must not travel twice. */
  async function run(op, data = {}) {
    if (pending && ['go', 'propose', 'rest', 'encounter'].includes(op)) return;
    pending++;
    const sent = queue.then(() => window.gravewrightRealtime.mapCommand('travel', { ...data, op, mapId: map.id }));
    queue = sent.catch(() => {});
    try {
      const result = await sent;
      panel.clear();
      // What a walk or a rest met is in the log.
      if (op === 'encounter') met = result.encounters; else if (['go', 'rest'].includes(op)) met = [];
      if (['go', 'propose'].includes(op)) legs = [];
      if (summary.enabled) void load();
    } catch (error) { panel.fail(error); if (summary.enabled) void load(); else panel.draw(); }
    finally { pending--; }
  }

  // Packages of the table's system add their rules here (api.travel in docs/en/module-api.md).
  // The element outlives each drawing of the window, so what they mounted stays.
  const extension = node('div', { class: 'travel-extension', 'data-travel-surface': true, 'data-scene-id': map.id, 'data-can-manage': String(gm) });

  // Drawing

  function draw() {
    if (frame || closed) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const view = board.viewport();
      if (closed || !view) return;
      const { screen } = projector(surface, view), size = grid.cell * view.scale;
      const line = (target, route, ends = []) => {
        target.replaceChildren();
        if (!route || route.length < 2) return;
        const points = route.map(cell => screen(middle(grid, cell))), path = points.map(({ x, y }) => `${x},${y}`).join(' ');
        target.append(shape('polyline', { class: 'travel-edge', points: path }), shape('polyline', { points: path }));
        for (const index of ends) target.append(shape('circle', { cx: points[index].x, cy: points[index].y, r: Math.min(6, size / 5) }));
        const last = points.at(-1);
        target.append(shape('circle', { class: 'travel-end', cx: last.x, cy: last.y, r: Math.min(10, size / 3) }));
      };
      const route = draft(), wait = stored();
      line(past, active ? state?.log.find(row => row.id === entry)?.cells.map(([q, r]) => ({ q, r })) : undefined);
      line(waiting, route.length ? undefined : wait, wait && take(wait).ends);
      line(drawn, route, state && take(route).ends);
      for (const layer of [here, cursor]) {
        layer.setAttribute('transform', `translate(${view.x},${view.y}) scale(${view.scale})`);
        layer.setAttribute('stroke-width', 2 / view.scale);
      }
      const at = party();
      here.setAttribute('d', at ? outline(grid, [keyOf(at)]) : '');
    });
  }

  // Pointer

  const under = event => {
    const box = surface.getBoundingClientRect(), view = board.viewport();
    return cellUnder(grid, { x: (event.clientX - box.left - view.x) / view.scale, y: (event.clientY - box.top - view.y) / view.scale });
  };
  const allowed = () => state && party() && (gm || summary.propose);
  function extend(cell) {
    const from = draft().at(-1) ?? party();
    if (keyOf(from) === keyOf(cell)) { undo(); return; }
    const leg = findRoute(grid, costs, value => inside(grid, value), from, cell);
    if (!leg) { panel.fail(Error('There is no way to this cell.')); return; }
    if (draft().length + leg.length > MAX_ROUTE) { panel.fail(Error(`Draw a route of 1 to ${MAX_ROUTE} cells.`)); return; }
    legs.push(leg); panel.clear(); panel.draw(); draw();
  }
  function undo() { legs.pop(); panel.draw(); draw(); }
  function clear() { legs = []; panel.draw(); draw(); }
  area.addEventListener('pointerdown', event => {
    if (event.button !== 0 || !allowed()) return;
    event.preventDefault(); event.stopPropagation();
    document.activeElement?.blur?.();
    const cell = under(event);
    if (inside(grid, cell)) extend(cell);
  }, { signal });
  area.addEventListener('pointermove', event => {
    const cell = under(event);
    cursor.setAttribute('d', allowed() && inside(grid, cell) ? outline(grid, [keyOf(cell)]) : '');
  }, { signal });
  area.addEventListener('pointerleave', () => cursor.setAttribute('d', ''), { signal });
  document.addEventListener('keydown', event => {
    if (!active || event.target.closest?.('input,textarea,select,[contenteditable],[role=dialog]')) return;
    if (event.key === 'Backspace' && legs.length) { event.preventDefault(); event.stopImmediatePropagation(); undo(); }
    if (event.key === 'Escape') {
      event.preventDefault(); event.stopImmediatePropagation();
      if (legs.length) clear(); else mergePatch({ _tool: 'select' });
    }
  }, { capture: true, signal });

  // Window

  const panel = createWindow({ id: 'map-travel', title: t('Travel'), symbol: 'Path', height: 640, translator, detachWindow, render(body) {
    const rows = !summary.enabled ? gm ? [enable()] : [] : !state ? [] : [date(), extension, ...encountered(met), ...journey(), gm && state.cell && state.tables.length > 0 && roll(), ...log(), gm && settings()];
    body.append(...rows.filter(Boolean));
  } });
  const { button, small, field, heading } = panel;
  const enable = () => panel.check('Travel on this map', 'enabled', summary.enabled, enabled => run('configure', { enabled }));
  const when = ({ day, turn }) => state.turns > 1 ? t('Day {day}, turn {turn}', { day, turn }) : t('Day {day}', { day });
  const date = () => node('div', { class: 'hex-panel__row travel-date' }, node('strong', { 'data-date': true }, when(state)),
    gm && state.turns > 1 && button('Pass turn', () => run('rest', { until: 'turn' }), { 'data-rest': 'turn' }),
    gm && button('Pass day', () => run('rest', { until: 'day' }), { 'data-rest': 'day' }));
  const encountered = found => found.map(({ table, name, result }) => node('div', { class: 'travel-met', 'data-met': true }, icon('Skull'),
    node('div', { translate: 'no' }, node('small', {}, table), node('strong', {}, name), result && node('p', {}, result))));
  const roll = () => button('Roll encounter', () => run('encounter'), { 'data-encounter': true }, 'Skull');
  const number = value => translator.number(rounded(value));
  /** Numbers of a route. With unknown cells they are the least it can take. */
  function figures({ cells, cost, days, unknown }) {
    const least = unknown ? '≥ ' : '';
    const rows = [['Cells', number(cells)], ['Movement', least + number(cost)], state.turns > 1 ? ['Turns', least + number(days * state.turns)] : ['Days', least + number(days)],
      ...unknown ? [['Unexplored cells', unknown]] : []];
    return node('dl', { class: 'travel-figures' }, ...rows.map(([label, value]) => node('div', {}, node('dt', {}, t(label)), node('dd', {}, String(value)))));
  }
  function journey() {
    if (!state.cell) return [node('p', { class: 'hex-panel__empty' }, t('The party is not on this map.'))];
    const route = draft(), cells = route.map(({ q, r }) => [q, r]);
    const walk = data => node('div', { class: 'hex-panel__row' },
      button('Travel one turn', () => run('go', { ...data, until: 'turn' }), { 'data-go': 'turn' }), button('Travel to the end', () => run('go', { ...data, until: 'end' }), { 'data-go': 'end' }));
    if (route.length) return [
      heading('Route', small('Undo', 'ArrowCounterClockwise', undo, { 'data-undo': true }), small('Clear', 'X', clear)), figures(take(route)),
      gm ? walk({ cells }) : button('Propose route', () => run('propose', { cells }), { 'data-propose': true }),
    ];
    const wait = stored();
    if (!wait) return [];
    const { player, mine, by } = state.route;
    return [
      heading('Route', (gm || mine) && small(gm && !mine ? 'Refuse' : 'Withdraw', 'X', () => run('cancel'), { 'data-cancel': true })),
      player && !mine && node('p', { translate: 'no', 'data-by': true }, by), figures(take(wait)), gm && walk({}),
    ];
  }
  function settings() {
    const numeric = (label, name, value, change, limits) => field(label, node('input', { type: 'number', name, value, ...limits, onchange: event => change(Number(event.target.value)) }));
    const token = node('select', { name: 'token', onchange: event => run('configure', { tokenId: event.target.value || null }) },
      new Option('', ''), ...state.tokens.map(row => new Option(row.name, row.id)));
    token.value = state.tokenId ?? '';
    const checks = node('select', { name: 'checks', onchange: event => run('configure', { checks: event.target.value }) },
      new Option(t('Each cell'), 'cell'), new Option(t('Each turn'), 'turn'));
    checks.value = state.checks;
    return node('details', { class: 'travel-settings', open: configuring, ontoggle: event => { configuring = event.currentTarget.open; } },
      node('summary', {}, t('Settings')), node('div', {}, enable(), field('Party token', token),
      node('div', { class: 'travel-pair' },
        numeric('Movement per turn', 'pace', state.pace, pace => run('configure', { pace }), { min: .1, max: 1000, step: 'any' }),
        numeric('Turns per day', 'turns', state.turns, turns => run('clock', { turns }), { min: 1, max: 24 }),
        numeric('Day', 'day', state.day, day => run('clock', { day }), { min: 1, max: 1000000 }),
        state.turns > 1 && numeric('Turn', 'turn', state.turn, turn => run('clock', { turn }), { min: 1, max: state.turns })),
      heading('Encounters'), encounterInput(state, state.tables, values => run('configure', values), { name: 'map', t, unset: t('No table'), own: false }),
      field('Check', checks), panel.check('Stop at encounters', 'stops', state.stops, stops => run('configure', { stops })),
      ...state.terrains.length ? [heading('Terrain'), node('div', { class: 'travel-terrains' }, ...state.terrains.map(terrain))] : []));
  }
  function terrain(row) {
    // A plain color only has its code for a name.
    const name = !row.imageId && row.kind ? t(KINDS[row.kind]) : row.name, swatch = node('i', { 'aria-hidden': 'true' });
    swatch.style.backgroundColor = row.color;
    if (row.imageId) swatch.style.backgroundImage = `url(/game/map-assets/${row.imageId})`;
    const type = node('select', { name: `kind-${row.id}`, 'aria-label': t('Terrain type'), onchange: event => run('terrain', { terrainId: row.id, kind: event.target.value }) },
      new Option(t('Terrain type'), ''), ...Object.entries(KINDS).map(([kind, label]) => new Option(t(label), kind)));
    type.value = row.kind;
    return node('div', { class: 'travel-terrain', 'data-terrain': row.id }, node('div', { class: 'hex-panel__row' }, swatch, node('span', { translate: 'no', title: name }, name),
      costInput(row.cost, cost => run('terrain', { terrainId: row.id, cost }), { name: `cost-${row.id}`, empty: String(row.usual), label: t('Travel cost'), blocked: t('Cannot be crossed') })), type,
    state.tables.length > 0 && encounterInput(row, state.tables, values => run('terrain', { terrainId: row.id, ...values }), { name: `terrain-${row.id}`, t, unset: t('By map') }));
  }
  function log() {
    if (!state.log.length) return [];
    return [heading('Travel log'), node('div', { class: 'travel-log' }, ...state.log.map(row => {
      const place = row.steps ? row.place || row.map : '', text = [node('strong', {}, when(row)), node('span', { translate: place ? 'no' : undefined }, place || (row.steps ? '' : t('Rest')))];
      const amount = state.turns > 1 ? t('Turns: {count}', { count: number(row.days * state.turns) }) : t('Days: {count}', { count: number(row.days) });
      const about = node('small', {}, row.steps ? `${t('Cells: {count}', { count: row.steps })} · ${amount}` : amount);
      const line = node('div', { class: 'hex-panel__row' }, row.cells.length
        ? node('button', { type: 'button', class: 'travel-log__entry', 'data-entry': row.id, 'aria-pressed': String(row.id === entry), onclick: () => { entry = row.id === entry ? undefined : row.id; panel.draw(); draw(); } }, ...text, about)
        : node('div', { class: 'travel-log__entry', 'data-entry': row.id }, ...text, about),
      gm && small('Remove from log', 'Trash', event => confirmRemoval({ title: 'Remove from log', name: when(row), owner: event.currentTarget, submitLabel: 'Remove', action: () => run('forget', { entryId: row.id }) })));
      const notes = row.notes.filter(note => note.text).map(note => node('p', { class: 'travel-note', translate: 'no' }, note.text));
      return row.encounters?.length || notes.length ? node('div', {}, line, ...notes, ...encountered(row.encounters ?? [])) : line;
    }))];
  }

  function choose(next) {
    if (next === active) return;
    active = next;
    area.style.display = active ? '' : 'none';
    if (active) panel.open(); else { legs = []; panel.close(); }
    draw();
  }
  const stop = effect(() => {
    const value = getPath('_tool');
    queueMicrotask(() => { if (!closed) choose(value === 'hex-travel' && Boolean(gm || summary.propose)); });
  });
  tool?.addEventListener('click', () => { if (active) panel.open(); }, { signal });
  window.addEventListener('gravewright:map-viewport', draw, { signal });
  window.addEventListener('gravewright:connected', () => { if (summary.enabled) void load(); }, { signal });
  // Roll tables are journals.
  if (gm) window.addEventListener('gravewright:journals', () => { if (summary.enabled && !pending) void load(); }, { signal });

  // In the classic interface both columns read as one panel, so they share the height.
  const rail = document.querySelector('.game-dock');
  const height = new ResizeObserver(() => column?.style.setProperty('--hex-rail-height', `${rail.offsetHeight}px`));
  if (rail) height.observe(rail);

  return {
    update(value = { enabled: false }, exploration) {
      const next = JSON.stringify([value, exploration?.explored, exploration?.sighted]);
      if (next === received || closed) return;
      received = next; summary = value;
      // The GM's column belongs to the map tools (workspace.js); a player only has this one.
      if (column && !gm) column.hidden = !summary.propose;
      if (summary.enabled) { void load(); return; }
      loading?.abort(); state = undefined; legs = [];
      tool?.removeAttribute('data-waiting');
      if (active && !gm) mergePatch({ _tool: 'select' });
      draw(); panel.refresh();
    },
    setMap() {
      const next = gridOf(map);
      if (JSON.stringify(next) === JSON.stringify(grid)) return;
      grid = next; legs = []; draw();
      if (summary.enabled) void load();
    },
    destroy() {
      closed = true;
      scope.abort(); loading?.abort(); cancelAnimationFrame(frame); height.disconnect(); stop();
      if (active) mergePatch({ _tool: 'select' });
      if (column && !gm) column.hidden = true;
      tool?.removeAttribute('data-waiting');
      panel.close(); lines.remove(); area.remove();
    },
  };
}
