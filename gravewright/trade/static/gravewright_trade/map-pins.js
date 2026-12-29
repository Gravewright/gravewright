import { gravewright } from '/static/gravewright_modules/frontend-api.js';
import { openFormModal, modalText } from '/static/gravewright_table/form-modal.js';
import { STOCK_TYPE, droppedStock } from './model.js';

/** Merchants and chests standing on the current map. They keep their size in grid cells at every zoom. */
export function stockPins(surface, board, map, gm, api) {
  const host = document.createElement('div'), status = document.createElement('p'), scope = new AbortController(), { signal } = scope;
  host.className = 'stock-pins'; status.className = 'stock-pins__status'; status.setAttribute('role', 'alert'); status.hidden = true;
  surface.append(host, status);
  const tableId = document.querySelector('#table-workspace').dataset.tableId, buttons = new Map();
  let rows = new Map(), moving, modal, shown;
  const fail = error => { if (!signal.aborted) { status.textContent = modalText(error.message); status.hidden = false; } };
  const position = event => {
    const rect = surface.getBoundingClientRect(), view = board.viewport();
    return { x: (event.clientX - rect.left - view.x) / view.scale, y: (event.clientY - rect.top - view.y) / view.scale };
  };
  async function command(action, data) {
    status.hidden = true;
    await api.command('stockPins', action, data);
    if (!signal.aborted) await api.read();
  }
  function locate() {
    const view = board.viewport();
    if (!view) return;
    for (const [id, button] of buttons) {
      const pin = moving?.id === id ? moving.preview : rows.get(id);
      button.style.setProperty('--stock-size', `${Math.max(16, pin.size * map.gridSize * map.imageScale * view.scale)}px`);
      button.style.transform = `translate(${view.x + pin.x * view.scale}px, ${view.y + pin.y * view.scale}px) translate(-50%, -50%)`;
    }
  }
  const open = pin => window.gravewrightStocks?.open(pin.kind, pin.stockId);
  const remove = pin => command('delete', { id: pin.id, version: pin.version });

  function edit(pin) {
    const table = gravewright.forTable(tableId), flags = [...(pin.kind === 'chest' ? [['shown', 'Visible while closed']] : []), ['open', 'Open to players']];
    modal = openFormModal(pin.label, [
      { name: 'size', type: 'number', label: modalText('Size (cells)'), value: pin.size, required: true },
      ...flags.map(([name, label]) => ({ name, type: 'checkbox', label: modalText(label), value: pin[name] })),
    ], async form => {
      const size = Number(form.elements.size.value), wanted = {};
      for (const [name] of flags) if (form.elements[name].checked !== pin[name]) wanted[name] = form.elements[name].checked;
      if (size !== pin.size) await command('update', { id: pin.id, version: pin.version, size });
      if (Object.keys(wanted).length) {
        const stock = await table.trade.get(pin.stockId);
        await table.trade.update({ id: stock.id, version: stock.version, ...wanted });
      }
    }, { key: 'stock-pin' });
    modal.classList.add('journal-marker-modal');
    Object.assign(modal.querySelector('[name=size]'), { min: .5, max: 8, step: .5 });
    const away = document.createElement('button'), options = modal;
    for (const check of modal.querySelectorAll('[type=checkbox]')) check.parentElement.prepend(check);
    away.type = 'button'; away.dataset.removeMarker = ''; away.textContent = modalText('Remove from map');
    away.onclick = async () => {
      away.disabled = true;
      try { await remove(pin); options.close(); }
      catch (error) { const alert = options.querySelector('[role=alert]'); alert.textContent = modalText(error.message); alert.hidden = false; away.disabled = false; }
    };
    options.querySelector('footer').prepend(away);
  }

  function build(id) {
    const button = document.createElement('button'), now = () => rows.get(id); button.type = 'button'; button.dataset.stockPin = id;
    button.addEventListener('dblclick', event => { event.stopPropagation(); if (!button._dragged) open(now()); });
    // Enter and Space arrive as a click without a pointer.
    button.addEventListener('click', event => { event.stopPropagation(); if (!event.detail) open(now()); });
    button.addEventListener('pointerdown', event => {
      if (event.button !== 0) return;
      event.stopPropagation(); button._dragged = false;
      if (!gm) return;
      const pin = now();
      moving = { id, pin, preview: pin, start: position(event), pointer: event.pointerId, moved: false };
      button.setPointerCapture(event.pointerId);
    });
    if (!gm) return button;
    button.setAttribute('aria-keyshortcuts', 'Delete Backspace');
    button.addEventListener('contextmenu', event => { event.preventDefault(); event.stopPropagation(); edit(now()); });
    button.addEventListener('pointermove', event => {
      if (moving?.id !== id || moving.pointer !== event.pointerId) return;
      const point = position(event), dx = point.x - moving.start.x, dy = point.y - moving.start.y;
      if (!moving.moved && Math.hypot(dx, dy) * board.viewport().scale < 4) return;
      moving.moved = button._dragged = true; moving.preview = { ...moving.pin, x: moving.pin.x + dx, y: moving.pin.y + dy }; locate();
    });
    button.addEventListener('pointerup', event => {
      if (moving?.id !== id || moving.pointer !== event.pointerId) return;
      const { moved, pin, preview } = moving;
      if (!moved) { moving = undefined; return; }
      // The new place stays on the screen until the server answers.
      const gesture = moving; gesture.pointer = undefined;
      void command('update', { id, version: pin.version, x: preview.x, y: preview.y }).catch(fail)
        .finally(() => { if (moving === gesture) moving = undefined; locate(); });
    });
    button.addEventListener('pointercancel', () => { moving = undefined; locate(); });
    button.addEventListener('keydown', event => {
      if (event.altKey || event.ctrlKey || event.metaKey || !['Delete', 'Backspace'].includes(event.key)) return;
      event.preventDefault(); event.stopPropagation();
      if (event.repeat || moving || button.getAttribute('aria-busy')) return;
      button.setAttribute('aria-busy', 'true');
      void remove(now()).catch(fail).finally(() => button.removeAttribute('aria-busy'));
    });
    return button;
  }
  function paint(button, pin) {
    button.className = 'stock-pin'; button.title = pin.label; button.setAttribute('aria-label', pin.label);
    button.classList.toggle('is-closed', gm && !pin.open && !pin.shown); button.classList.toggle('is-empty', pin.look === 'empty'); button.classList.toggle('is-covered', Boolean(pin.covered));
    const symbol = pin.kind === 'chest' ? (pin.look === 'closed' ? 'chest-closed' : 'chest') : 'merchant', face = pin.image || symbol;
    if (button._face === face) return;
    button._face = face;
    if (pin.image) { const picture = document.createElement('img'); picture.src = pin.image; picture.alt = ''; picture.draggable = false; button.replaceChildren(picture); }
    else button.replaceChildren(document.querySelector('#trade-icons').content.querySelector(`[data-icon="${symbol}"]`).firstElementChild.cloneNode(true));
  }
  function update(state) {
    if (signal.aborted) return;
    rows = new Map((state.stockPins || []).map(pin => [pin.id, pin]));
    if (moving && !rows.has(moving.id)) moving = undefined;
    for (const [id, button] of buttons) if (!rows.has(id)) { button.remove(); buttons.delete(id); }
    for (const [id, pin] of rows) {
      if (!buttons.has(id)) { buttons.set(id, build(id)); host.append(buttons.get(id)); }
      paint(buttons.get(id), pin);
    }
    locate();
    // Which stocks a player reaches depends on where they stand.
    const key = [...rows.values()].map(pin => pin.stockId).sort().join();
    if (key !== shown) { shown = key; window.dispatchEvent(new CustomEvent('gravewright:stock-pins', { detail: { sceneId: map.id } })); }
  }
  const place = (stockId, point) => command('create', { stockId, ...point, size: 1 }).catch(fail);
  if (gm) {
    surface.addEventListener('dragover', event => {
      if (event.dataTransfer?.types.includes(STOCK_TYPE)) { event.preventDefault(); event.dataTransfer.dropEffect = 'copy'; }
    }, { signal, capture: true });
    surface.addEventListener('drop', event => {
      const stockId = event.dataTransfer && droppedStock(event.dataTransfer, tableId);
      if (!stockId) return;
      event.preventDefault(); event.stopImmediatePropagation(); void place(stockId, position(event));
    }, { signal, capture: true });
    window.addEventListener('gravewright:place-stock', event => {
      const rect = surface.getBoundingClientRect();
      event.detail.placed = true;
      void place(event.detail.id, position({ clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2 }));
    }, { signal });
  }
  window.addEventListener('gravewright:map-viewport', locate, { signal });
  return { update, setMap: locate, destroy() { scope.abort(); moving = undefined; modal?.close(); host.remove(); status.remove(); } };
}
