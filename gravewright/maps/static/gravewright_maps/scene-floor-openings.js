import { confirmRemoval, openFormModal } from '/static/gravewright_table/form-modal.js';
import { button, floorState, geometryPreview, polygonFields, rectangle, showFormError } from './scene-floor-shapes.js';

/** Surfaces and their holes stay ordinary scene objects, including authored polygons. */
export function openFloorOpenings(map, { command, refresh, signal, t }) {
  const modal = openFormModal(t('Floor openings'), [], async () => {}, { key: 'floor-openings' });
  const lifetime = new AbortController(); let editor;
  modal.querySelector('[type=submit]').hidden = true;
  modal.querySelector('[data-cancel]').textContent = t('Close');
  modal.addEventListener('close', () => { lifetime.abort(); editor?.close(true); signal.removeEventListener('abort', close); }, { once: true });
  const close = () => modal.close(true); signal.addEventListener('abort', close, { once: true });
  const fields = modal.querySelector('[data-fields]'), list = document.createElement('div'); list.className = 'floor-object-list';
  fields.append(button('Create floor surface', () => edit(), t), list);
  async function load() {
    const state = await floorState(map, lifetime.signal, t); list.replaceChildren();
    if (!state.surfaces?.length) { const empty = document.createElement('p'); empty.textContent = t('No floor surfaces.'); list.append(empty); }
    for (const surface of state.surfaces || []) {
      const row = document.createElement('div'); row.className = 'floor-object-row'; row.dataset.surfaceId = surface.id;
      const name = document.createElement('strong'); name.textContent = surface.name || t('Floor surface'); name.translate = false;
      const count = document.createElement('span'); count.textContent = `${t('Openings')}: ${surface.openings.length} · ${t(surface.enabled ? 'Enabled' : 'Disabled')}`;
      row.append(name, count, button('Edit', () => edit(surface), t), button('Remove floor surface', () => confirmRemoval({
        title: 'Remove floor surface', name: surface.name, owner: modal,
        action: async () => { await mutate('delete', { id: surface.id, expectedVersion: surface.version }); },
      }), t)); list.append(row);
    }
  }
  async function mutate(action, data) {
    try { await command('objects', { mapId: map.id, area: 'surfaces', action, data }); }
    catch (error) {
      try { await refresh(); await load(); } catch { /* Keep the original write failure visible. */ }
      throw Error(t(error.message));
    }
    try { await refresh(); await load(); }
    catch (error) { if (!lifetime.signal.aborted) showFormError(modal, error, t); }
  }
  function edit(surface) {
    let outline = structuredClone(surface?.polygon || rectangle({ x: 0, y: 0, width: map.width, height: map.height }));
    let holes = structuredClone(surface?.openings || []);
    editor = openFormModal(t(surface ? 'Edit floor surface' : 'Create floor surface'), [
      { name: 'name', label: t('Name'), value: surface?.name || '', required: true },
      { name: 'kind', label: t('Surface'), value: surface?.kind || 'floor', options: [{ value: 'floor', label: t('Floor') }, { value: 'ceiling', label: t('Ceiling') }] },
      { name: 'bottom', label: t('Lower elevation'), type: 'number', value: surface?.bottom ?? map.floor?.bottom ?? 0, required: true },
      { name: 'top', label: t('Upper elevation'), type: 'number', value: surface?.top ?? map.floor?.bottom ?? 0, required: true },
      { name: 'enabled', label: t('Enabled'), type: 'checkbox', value: surface?.enabled !== false },
      ...[['vision', 'Vision'], ['light', 'Light'], ['sound', 'Sound'], ['movement', 'Movement']].map(([key, caption]) => ({
        name: key, label: t(caption), value: surface?.channels?.[key] || 'block', options: [{ value: 'block', label: t('Block') }, { value: 'pass', label: t('Pass') }],
      })),
    ], async form => {
      const data = { name: form.elements.name.value.trim(), kind: form.elements.kind.value,
        bottom: Number(form.elements.bottom.value), top: Number(form.elements.top.value), enabled: form.elements.enabled.checked,
        polygon: outline, openings: holes, channels: Object.fromEntries(['vision', 'light', 'sound', 'movement'].map(key => [key, form.elements[key].value])) };
      if (surface) Object.assign(data, { id: surface.id, expectedVersion: surface.version });
      await mutate(surface ? 'update' : 'create', data);
    }, { key: 'floor-surface-editor', nested: true, owner: modal });
    const body = editor.querySelector('[data-fields]');
    const preview = geometryPreview(map, t), holeFields = document.createElement('div'); holeFields.className = 'floor-opening-list';
    const redraw = () => preview.draw(outline, holes);
    body.append(preview.element, polygonFields({ points: outline, name: 'surface', caption: 'Boundary', maximum: 64,
      changed: value => { outline = value; redraw(); }, t, owner: editor }), holeFields);
    const add = button('Add opening', () => {
      const x = outline.reduce((sum, p) => sum + p[0], 0) / outline.length, y = outline.reduce((sum, p) => sum + p[1], 0) / outline.length;
      const size = Math.max(1, Math.min(map.width, map.height) / 10);
      holes.push(rectangle({ x: x - size / 2, y: y - size / 2, width: size, height: size })); renderHoles(); redraw();
    }, t); body.append(add);
    function renderHoles() {
      holeFields.replaceChildren(); add.disabled = holes.length >= 16;
      holes.forEach((points, index) => {
        const field = polygonFields({ points, name: `opening${index}`, caption: 'Opening', changed: value => { holes[index] = value; redraw(); }, t, owner: editor });
        field.dataset.openingIndex = index;
        field.append(button('Remove opening', () => confirmRemoval({ title: 'Remove opening', owner: editor,
          action: () => { holes.splice(index, 1); renderHoles(); redraw(); } }), t)); holeFields.append(field);
      });
    }
    for (const input of editor.querySelectorAll('input[type=number]')) input.step = 'any';
    editor.querySelector('[name=name]').maxLength = 200; renderHoles(); redraw();
  }
  void load().catch(error => { if (!lifetime.signal.aborted) showFormError(modal, error, t); });
  return modal;
}
