/** The GM's map tools: regions, places and the maps they open. */
import { effect, getPath, mergePatch } from '/static/gravewright_web/vendor/datastar-1.0.3.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { detachWindow } from '/static/gravewright_table/window-controls.js';
import { brush, cellUnder, createHexState, encode, gridOf, heart, inside, isSquare, keyOf, middle, outline, pointValues } from './model.js';
import { createHexPanel } from './panel.js';

const SVG = 'http://www.w3.org/2000/svg', MAX_BRUSH = 21;
const shape = (tag, attrs = {}, ...children) => {
  const element = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attrs)) if (value !== undefined) element.setAttribute(name, value);
  element.append(...children);
  return element;
};

export function hexWorkspace(surface, board, map) {
  const translator = createTranslator(), t = translator.t, scope = new AbortController(), { signal } = scope;
  const column = document.querySelector('[data-hex-tools]'), storage = `gravewright.hexes.${map.containerId}`;
  const labels = shape('svg', { class: 'hex-labels' }), area = shape('svg', { class: 'hex-area' });
  const landing = shape('path', { class: 'hex-labels__landing' });
  const world = shape('g'), regions = shape('g'), marks = shape('g'), chosen = shape('path', { class: 'hex-area__chosen' });
  const cursor = shape('path', { class: 'hex-area__cursor' });
  world.append(regions, landing);
  labels.append(world, marks);
  const front = shape('g', {}, chosen, cursor);
  area.append(front);
  surface.append(labels, area);
  let grid, state, closed = false, tool = null, stroke, pointer, stale = false, announced, pending = 0, queue = Promise.resolve(),
    loading, frame = 0;
  const selection = new Set();
  const options = { visible: true, size: 1, regionId: null, removing: false };
  try { Object.assign(options, JSON.parse(localStorage.getItem(storage))); } catch { /* Defaults apply. */ }
  options.regionId = null; options.removing = false;
  const store = () => {
    const { visible, size } = options;
    try { localStorage.setItem(storage, JSON.stringify({ visible, size })); } catch { /* Kept for this visit. */ }
  };

  // Server state

  async function load() {
    if (closed || !grid) return;
    loading?.abort();
    const request = loading = new AbortController();
    try {
      const response = await fetch(`/api/maps/${map.id}/hexes`, { cache: 'no-store', signal: request.signal });
      if (!response.ok) throw Error(t('Could not load the map contents.'));
      const value = await response.json();
      if (closed || request.signal.aborted || !grid) return;
      // A stroke or a command under way would be undone on the screen by this older answer.
      if (pending || stroke) { stale = true; return; }
      state = createHexState(value);
      stale = false; announced = undefined;
      if (!state.regions.has(options.regionId)) options.regionId = null;
      draw(); panel.refresh();
    } catch (error) { if (error.name !== 'AbortError') panel.fail(error); }
  }
  const settle = () => { if (!pending && !stroke && (stale || announced !== undefined && announced !== state?.version)) void load(); };
  /** Send one operation after the ones before it. The screen may already show its effect. */
  function run(op, data = {}, { reload = false } = {}) {
    pending++;
    const sent = queue.then(() => window.gravewrightRealtime.mapCommand('hexes', { ...data, op, mapId: map.id }));
    queue = sent.catch(() => {});
    return sent.then(result => {
      if (reload || !state || result.version !== state.version + 1) stale = true; else state.version = result.version;
      panel.clear();
      return result;
    }, error => { stale = true; panel.fail(error); throw error; }).finally(() => { pending--; settle(); });
  }

  // Drawing

  /** Regions keep map coordinates; only their names and the markers follow the zoom. */
  function draw() {
    regions.replaceChildren();
    const shown = Boolean(grid && state && options.visible);
    labels.style.display = shown ? '' : 'none';
    if (shown) for (const region of state.regions.values())
      regions.append(shape('path', { d: outline(grid, region.keys), fill: region.color, stroke: region.color, 'data-region-id': region.id }));
    drawSelection();
    follow();
  }
  function drawSelection() {
    chosen.setAttribute('d', grid && selection.size && tool === 'point' ? outline(grid, selection) : '');
  }
  function follow() {
    if (frame || closed) return;
    frame = requestAnimationFrame(() => { frame = 0; if (!closed) drawMarks(); });
  }
  function drawMarks() {
    const view = board.viewport();
    if (!view) return;
    const transform = `translate(${view.x},${view.y}) scale(${view.scale})`;
    world.setAttribute('transform', transform); front.setAttribute('transform', transform);
    for (const layer of [world, front]) layer.setAttribute('stroke-width', 2 / view.scale);
    marks.replaceChildren();
    if (!grid || !state || !options.visible) return;
    const size = grid.cell * view.scale, { width, height } = surface.getBoundingClientRect();
    const screen = point => ({ x: view.x + point.x * view.scale, y: view.y + point.y * view.scale });
    const near = ({ x, y }) => x > -100 && y > -40 && x < width + 100 && y < height + 40;
    // Markers narrower than this would cover each other.
    if (size >= 14) for (const place of state.places.values()) {
      const at = screen(middle(grid, place));
      if (!near(at)) continue;
      const mark = shape('g', { class: 'hex-place', transform: `translate(${at.x},${at.y})`, 'data-place': keyOf(place) });
      if (place.points.length) mark.append(shape('path', { class: 'hex-place__pin', d: 'M0 7C-4 1 -6 -1 -6 -5A6 6 0 0 1 6 -5C6 -1 4 1 0 7Z' }), shape('circle', { cy: -5, r: 2 }));
      else mark.append(shape('circle', { class: 'hex-place__note', r: 3 }));
      const name = place.name || (place.points.length === 1 ? place.points[0].name : '');
      if (name && size >= 40) { const text = shape('text', { y: 20 }); text.textContent = name; mark.append(text); }
      marks.append(mark);
    }
    for (const region of state.regions.values()) {
      const at = screen(region.heart ??= heart(grid, region.keys));
      if (!near(at)) continue;
      const label = shape('g', { class: 'hex-region', transform: `translate(${at.x},${at.y - Math.min(18, size / 4)})`, 'data-region-label': region.id });
      const text = shape('text'); text.textContent = region.name;
      label.append(text);
      const layer = region.layerId && scenes().find(row => row.id === region.layerId);
      if (layer) {
        label.classList.add('hex-region--open');
        label.setAttribute('role', 'button'); label.setAttribute('tabindex', '0');
        label.setAttribute('aria-label', t('Open map: {name}', { name: layer.name }));
        label.addEventListener('pointerdown', event => event.stopPropagation());
        const here = event => ({ x: event.clientX, y: event.clientY });
        label.addEventListener('click', event => open(layer.id, here(event)));
        label.addEventListener('pointerenter', () => window.gravewrightMaps.approach(layer.id));
        label.addEventListener('keydown', event => { if (['Enter', ' '].includes(event.key)) { event.preventDefault(); open(layer.id); } });
      }
      marks.append(label);
      if (!layer) continue;
      // The frame around the name shows that it can be opened.
      const box = text.getBBox();
      label.prepend(shape('rect', { x: box.x - 24, y: box.y - 4, width: box.width + 32, height: box.height + 8, rx: 5 }));
      const symbol = document.getElementById('map-hex-icons').content.querySelector('[data-hex-icon=Stack]').firstElementChild.cloneNode(true);
      for (const [name, value] of Object.entries({ x: box.x - 18, y: box.y + box.height / 2 - 7, width: 14, height: 14 })) symbol.setAttribute(name, value);
      label.append(symbol);
    }
  }

  // Pointer

  const point = event => {
    const box = surface.getBoundingClientRect(), view = board.viewport();
    return { x: (event.clientX - box.left - view.x) / view.scale, y: (event.clientY - box.top - view.y) / view.scale };
  };
  const width = () => tool === 'region' ? options.size : 1;
  function begin(event) {
    if (event.button !== 0 || !state || !grid) return;
    event.preventDefault(); event.stopPropagation();
    // Leaving a field saves it before another cell opens.
    document.activeElement?.blur?.();
    const at = point(event), hex = cellUnder(grid, at);
    if (tool === 'point') {
      if (!inside(grid, hex)) return;
      selection.clear(); selection.add(keyOf(hex));
      drawSelection(); panel.show({ point: !state.places.has(keyOf(hex)) });
      return;
    }
    stroke = { keys: new Set() };
    pointer = { id: event.pointerId, at };
    area.setPointerCapture(event.pointerId);
    extend(at);
  }
  function extend(at) {
    const keys = brush(grid, pointer.at, at, width());
    pointer.at = at;
    for (const key of keys) stroke.keys.add(key);
  }
  function hover(at) {
    if (!grid || !at) { cursor.setAttribute('d', ''); return; }
    const keys = tool === 'region' && stroke ? stroke.keys : brush(grid, at, at, width());
    cursor.setAttribute('d', keys.size ? outline(grid, keys) : '');
  }
  function end(event, cancelled) {
    if (!pointer || pointer.id !== event.pointerId) return;
    if (area.hasPointerCapture(pointer.id)) area.releasePointerCapture(pointer.id);
    pointer = undefined;
    const done = stroke; stroke = undefined;
    if (tool === 'region' && !cancelled && done.keys.size) region(done.keys);
    hover(point(event)); settle();
  }
  /** A drawn area extends or reduces the chosen region, or becomes a new one. */
  function region(keys) {
    const row = state.regions.get(options.regionId);
    if (!row) { panel.newRegion(keys); return; }
    void run('region-cells', { regionId: row.id, [options.removing ? 'remove' : 'add']: encode(keys) }, { reload: true }).catch(() => {});
  }
  area.addEventListener('pointerdown', begin, { signal });
  area.addEventListener('pointermove', event => {
    const at = point(event);
    if (pointer?.id === event.pointerId) { event.stopPropagation(); extend(at); }
    hover(at);
  }, { signal });
  area.addEventListener('pointerup', event => end(event, false), { signal });
  area.addEventListener('pointercancel', event => end(event, true), { signal });
  area.addEventListener('pointerleave', () => { if (!pointer) hover(); }, { signal });
  area.addEventListener('wheel', event => {
    if (!event.altKey || tool !== 'region') return;
    event.preventDefault(); event.stopPropagation();
    set({ size: Math.max(1, Math.min(MAX_BRUSH, options.size + (event.deltaY > 0 ? -1 : 1))) });
    hover(point(event));
  }, { signal, passive: false });

  // Maps dragged from the scene list

  /** A region without a map receives the one that is dropped; anywhere else it becomes a point of interest. */
  function target(event) {
    const scene = event.dataTransfer?.types.includes('application/x-gravewright-scene') && window.gravewrightMaps.dragged;
    if (!scene || scene.id === map.id || !state) return;
    const cell = cellUnder(grid, point(event)), key = keyOf(cell), row = state.regions.get(state.regionAt.get(key));
    if (!inside(grid, cell)) return;
    return row && !row.layerId ? { scene, region: row, keys: row.keys } : { scene, cell, keys: [key] };
  }
  const aim = found => landing.setAttribute('d', found ? outline(grid, found.keys) : '');
  async function receive({ scene, region: row, cell }) {
    if (!options.visible) set({ visible: true });
    if (row) { await run('link', { regionId: row.id, sceneId: scene.id }, { reload: true }); return; }
    const place = state.places.get(keyOf(cell));
    const saved = await run('place-save', { ...cell, version: place?.version ?? 0, name: place?.name ?? '', notes: place?.notes ?? '',
      points: [...(place?.points ?? []).map(pointValues), { name: scene.name }] }, { reload: true });
    await run('link', { ...cell, pointId: saved.place.points.at(-1).id, sceneId: scene.id }, { reload: true });
  }
  surface.addEventListener('dragover', event => {
    const found = target(event);
    aim(found);
    if (found) { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }
  }, { signal });
  surface.addEventListener('dragleave', event => { if (!surface.contains(event.relatedTarget)) aim(); }, { signal });
  surface.addEventListener('drop', event => {
    const found = target(event);
    aim();
    if (!found) return;
    event.preventDefault(); event.stopPropagation();
    receive(found).catch(error => window.gravewrightMaps.report(translator.t(error.message)));
  }, { signal });

  // Tools

  const scenes = () => window.gravewrightMaps.scenes;
  const open = (id, at) => window.dispatchEvent(new CustomEvent('gravewright:open-scene', { detail: { id, at } }));
  function set(values) {
    Object.assign(options, values);
    store();
    if ('visible' in values) draw();
    sync(); panel.options();
  }
  function choose(next) {
    if (next === tool) return;
    if (pointer) end({ pointerId: pointer.id, clientX: 0, clientY: 0 }, true);
    tool = next;
    area.style.display = tool ? '' : 'none';
    hover(); drawSelection();
    if (tool && !options.visible) set({ visible: true });
    if (tool) panel.show(); else panel.close();
    sync();
  }
  function sync() {
    if (!column) return;
    column.hidden = false;
    column.querySelector('[data-hex-action=overlay]').setAttribute('aria-pressed', String(options.visible));
    // While a tool draws, a name under the pointer must not catch the stroke.
    labels.classList.toggle('hex-labels--still', Boolean(tool));
  }
  const panel = createHexPanel({ map, t, translator, run, set, open, scenes, detachWindow, MAX_BRUSH,
    get state() { return state; }, get tool() { return tool; }, options, selection, redraw() { draw(); } });
  column?.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (button?.dataset.hexAction === 'layer') window.gravewrightMaps.createLayer(map.id);
    if (button?.dataset.hexAction === 'overlay') set({ visible: !options.visible });
    // The tool that is already chosen brings its panel back.
    if (button?.dataset.hexTool === tool) panel.show();
  }, { signal });
  const stop = effect(() => {
    const value = getPath('_tool');
    queueMicrotask(() => { if (!closed) choose(value?.startsWith('hex-') ? value.slice(4) : null); });
  });
  function key(event) {
    if (!tool || event.target.closest?.('input,textarea,select,[contenteditable],[role=dialog]')) return;
    if (event.key === 'Escape') {
      event.preventDefault(); event.stopImmediatePropagation();
      if (selection.size) { selection.clear(); drawSelection(); panel.show(); } else mergePatch({ _tool: 'select' });
    }
  }
  document.addEventListener('keydown', key, { capture: true, signal });
  window.addEventListener('gravewright:map-viewport', follow, { signal });
  window.addEventListener('gravewright:maps', () => { follow(); panel.scenes(); }, { signal });
  window.addEventListener('gravewright:journals', () => { if ([...state?.places.values() ?? []].some(row => row.points.some(entry => entry.journalId))) void load(); }, { signal });
  window.addEventListener('gravewright:connected', () => void load(), { signal });
  window.addEventListener('gravewright:map-hexes', ({ detail }) => {
    if (detail.mapId !== map.id) return;
    // Version zero means that nothing was written here yet.
    announced = detail.version || undefined;
    if (!detail.version) stale = true;
    settle();
  }, { signal });
  function setMap() {
    const next = gridOf(map), before = JSON.stringify(grid);
    grid = next;
    if (JSON.stringify(next) === before) return;
    // Squares and hexagons keep their own contents.
    if (before && (JSON.parse(before).type === 'square') !== isSquare(next)) {
      loading?.abort(); state = pointer = stroke = undefined; selection.clear();
      panel.refresh();
    }
    for (const row of state?.regions.values() ?? []) row.heart = undefined;
    draw(); sync();
    if (!state) void load();
  }
  // In the classic interface both columns read as one panel, so they share the height.
  const rail = document.querySelector('.game-dock');
  const height = new ResizeObserver(() => column?.style.setProperty('--hex-rail-height', `${rail.offsetHeight}px`));
  if (rail) height.observe(rail);
  area.style.display = 'none';
  setMap(); sync();
  return { setMap, destroy() {
    closed = true;
    scope.abort(); height.disconnect(); loading?.abort(); cancelAnimationFrame(frame); stop();
    if (getPath('_tool')?.startsWith('hex-')) mergePatch({ _tool: 'select' });
    if (column) column.hidden = true;
    panel.destroy(); labels.remove(); area.remove();
  } };
}
