import { confirmRemoval, openFormModal } from '/static/gravewright_table/form-modal.js';
import { button, floorState, showFormError } from './scene-floor-shapes.js';

const isFloor = map => Number.isFinite(map?.floor?.bottom);
const building = map => isFloor(map) ? map.parentId : map.id;
export const stairDestinations = (maps, source) => maps.filter(map => map.id !== source.id && building(map) === building(source));
const rect = (map, prefix, geometry = {}) => ['x', 'y', 'width', 'height'].map(key => ({ name: prefix + key[0].toUpperCase() + key.slice(1),
  label: ({ x: 'X (px)', y: 'Y (px)', width: 'Width (px)', height: 'Height (px)' })[key], type: 'number', required: true,
  value: geometry[key] ?? ({ x: Math.max(0, map.width / 2 - 50), y: Math.max(0, map.height / 2 - 50), width: Math.min(100, map.width), height: Math.min(100, map.height) })[key] }));
const geometry = (form, prefix) => ({ shape: 'rect', ...Object.fromEntries(['x', 'y', 'width', 'height'].map(key => [key,
  Number(form.elements[prefix + key[0].toUpperCase() + key.slice(1)].value)])) });

/** Also mounted in the ordinary region editor; transitions never become a second object type. */
export function mountStairFields(modal, { zone, sceneId, campaignId, signal, t }) {
  const unavailable = id => t('Unavailable: {0}').replace('{0}', String(id));
  const fieldset = document.createElement('fieldset'); fieldset.className = 'floor-shape-fields'; fieldset.dataset.stairFields = '';
  const legend = document.createElement('legend'); legend.textContent = t('Automatic stairs'); fieldset.append(legend);
  const destination = document.createElement('select'); destination.name = 'destinationSceneId';
  const landing = document.createElement('select'); landing.name = 'destinationRegionId';
  const follow = document.createElement('input'); follow.type = 'checkbox'; follow.name = 'followController'; follow.checked = zone.region.transition?.followController !== false;
  for (const [caption, control] of [['Destination map', destination], ['Destination region', landing], ['Move the controlling player to the destination', follow]]) {
    const label = document.createElement('label'), text = document.createElement('span'); text.textContent = t(caption); label.append(text, control); fieldset.append(label);
  }
  const status = document.createElement('p'); status.setAttribute('role', 'status'); fieldset.append(status);
  modal.querySelector('[data-fields]').append(fieldset);
  let maps = [], loadError, pending, sequence = 0;
  const transition = zone.region.transition;
  destination.add(new Option(t('None'), ''));
  if (transition) {
    destination.add(new Option(unavailable(transition.destinationSceneId), transition.destinationSceneId));
    destination.value = transition.destinationSceneId;
    landing.add(new Option(unavailable(transition.destinationRegionId), transition.destinationRegionId));
    landing.value = transition.destinationRegionId;
  }
  async function loadRegions(preferred) {
    const turn = ++sequence; landing.replaceChildren(); landing.disabled = true; follow.disabled = !destination.value;
    landing.required = Boolean(destination.value); status.textContent = '';
    if (!destination.value) { loadError = null; return; }
    status.textContent = t('Loading regions...');
    // A removed map must not prevent renaming or disabling its existing stairs.
    if (preferred) landing.add(new Option(unavailable(preferred), preferred));
    try {
      const target = maps.find(map => map.id === destination.value);
      if (!target) throw Error('The stairs destination is unavailable.');
      const state = await floorState(target, signal, t);
      if (turn !== sequence || signal.aborted) return;
      landing.replaceChildren();
      for (const row of state.zones.filter(row => row.region && row.geometry?.shape === 'rect')) landing.add(new Option(row.region.name || row.id, row.id));
      const missing = preferred && ![...landing.options].some(option => option.value === preferred);
      if (missing) landing.add(new Option(unavailable(preferred), preferred));
      if (preferred) landing.value = preferred;
      status.textContent = missing ? t('The stairs destination is unavailable.') : landing.options.length ? '' : t('No presence regions on this map.');
      landing.disabled = !landing.options.length; loadError = null;
    } catch (error) { if (!signal.aborted && turn === sequence) { loadError = error; status.textContent = t(error.message); } }
  }
  destination.addEventListener('change', () => { pending = loadRegions(); });
  const ready = (async () => {
    destination.disabled = true; status.textContent = t('Loading scenes...');
    try {
      const response = await fetch(`/api/containers/${encodeURIComponent(campaignId)}/scenes`, { cache: 'no-store', signal });
      const data = await response.json(); signal.throwIfAborted(); if (!response.ok) throw Error(data.error || 'Could not load scene.');
      const source = data.maps.find(map => map.id === sceneId);
      maps = source ? stairDestinations(data.maps, source) : [];
      destination.replaceChildren(new Option(t('None'), ''));
      for (const map of maps) destination.add(new Option(map.name, map.id));
      if (transition && !maps.some(map => map.id === transition.destinationSceneId)) {
        destination.add(new Option(unavailable(transition.destinationSceneId), transition.destinationSceneId));
      }
      destination.value = transition?.destinationSceneId || ''; destination.disabled = false;
      pending = loadRegions(transition?.destinationRegionId); await pending;
    } catch (error) { if (!signal.aborted) { loadError = error; destination.disabled = false; status.textContent = t(error.message); } }
  })();
  return { ready, async value() {
    await ready; await pending; signal.throwIfAborted();
    if (!destination.value) {
      if (transition) {
        const confirmed = await new Promise(resolve => {
          const confirmation = confirmRemoval({ title: 'Remove stair connection', owner: modal, action: () => resolve(true), submitLabel: 'Remove' });
          if (!confirmation) resolve(false); else confirmation.addEventListener('close', () => resolve(false), { once: true });
        });
        if (!confirmed) throw Error(t('No changes saved.'));
      }
      return null;
    }
    if (transition && destination.value === transition.destinationSceneId && landing.value === transition.destinationRegionId
      && follow.checked === (transition.followController !== false)) return structuredClone(transition);
    if (loadError) throw Error(t(loadError.message));
    if (!landing.value) throw Error(t('Choose a destination presence region on that floor.'));
    return { destinationSceneId: destination.value, destinationRegionId: landing.value, followController: follow.checked };
  } };
}

export function openStairs(map, { maps, command, refresh, signal, t }) {
  const modal = openFormModal(t('Stairs'), [], async () => {}, { key: 'floor-stairs' });
  const lifetime = new AbortController(); let editor;
  modal.querySelector('[type=submit]').hidden = true; modal.querySelector('[data-cancel]').textContent = t('Close');
  const close = () => modal.close(true); signal.addEventListener('abort', close, { once: true });
  modal.addEventListener('close', () => { lifetime.abort(); editor?.close(true); signal.removeEventListener('abort', close); }, { once: true });
  const list = document.createElement('div'); list.className = 'floor-object-list';
  const create = button('Create stairs', () => edit(), t); create.disabled = !stairDestinations(maps(), map).length;
  modal.querySelector('[data-fields]').append(create, list);
  async function load() {
    const state = await floorState(map, lifetime.signal, t); list.replaceChildren();
    const rows = state.zones.filter(row => row.region && row.geometry?.shape === 'rect');
    if (!rows.length) { const empty = document.createElement('p'); empty.textContent = t('No stairs or landing regions.'); list.append(empty); }
    for (const zone of rows) {
      const row = document.createElement('div'); row.className = 'floor-object-row'; row.dataset.stairRegionId = zone.id;
      const name = document.createElement('strong'); name.textContent = zone.region.name; name.translate = false;
      const status = document.createElement('span'), target = maps().find(candidate => candidate.id === zone.region.transition?.destinationSceneId);
      status.textContent = `${target?.name || t('Landing region')} · ${t(zone.enabled ? 'Enabled' : 'Disabled')}`;
      row.append(name, status, button('Edit', () => edit(zone), t), button('Remove stairs region', () => confirmRemoval({
        title: 'Remove stairs region', name: zone.region.name, owner: modal,
        text: 'Stairs linked to this region will stop transferring tokens.',
        action: () => mutate('objects', { mapId: map.id, area: 'zones', action: 'delete', data: { zone_id: zone.id, expected_version: zone.version } }),
      }), t)); list.append(row);
    }
  }
  async function mutate(action, payload) {
    try { await command(action, payload); }
    catch (error) {
      try { await refresh(); await load(); } catch { /* Keep the original write failure visible. */ }
      throw Error(t(error.message));
    }
    try { await refresh(); await load(); }
    catch (error) { if (!lifetime.signal.aborted) showFormError(modal, error, t); }
  }
  function edit(zone) {
    const source = maps().find(row => row.id === map.id) || map, targets = stairDestinations(maps(), source);
    const target = targets[0]; let transitions;
    const fields = [
      { name: 'name', label: 'Name', value: zone?.region.name || '', required: true },
      { name: 'enabled', label: 'Enabled', type: 'checkbox', value: zone?.enabled !== false },
      ...rect(source, 'source', zone?.geometry),
      ...(!zone && target ? [
        { name: 'destinationSceneId', label: 'Destination map', options: targets.map(row => ({ value: row.id, label: row.name })), value: target.id, required: true },
        ...rect(target, 'destination'),
        { name: 'bidirectional', label: 'Both directions', type: 'checkbox', value: true },
        { name: 'followController', label: 'Move the controlling player to the destination', type: 'checkbox', value: true },
      ] : []),
    ].map(field => ({ ...field, label: t(field.label) }));
    editor = openFormModal(t(zone ? 'Edit stairs region' : 'Create stairs'), fields, async form => {
      if (zone) await mutate('objects', { mapId: map.id, area: 'zones', action: 'update', data: { zone_id: zone.id, expected_version: zone.version,
        patch: { enabled: form.elements.enabled.checked, geometry: geometry(form, 'source'),
          region: { name: form.elements.name.value.trim(), transition: await transitions.value() } } } });
      else {
        const targetId = form.elements.destinationSceneId.value;
        await mutate('stairs-create', { mapId: map.id, name: form.elements.name.value.trim(), enabled: form.elements.enabled.checked,
          geometry: geometry(form, 'source'), destinationSceneId: targetId, destinationGeometry: geometry(form, 'destination'),
          bidirectional: form.elements.bidirectional.checked, followController: form.elements.followController.checked,
          expectedSourceVersion: source.version, expectedDestinationVersion: targets.find(row => row.id === targetId).version });
      }
    }, { key: 'floor-stairs-editor', nested: true, owner: modal });
    const own = new AbortController(), abort = () => own.abort(); lifetime.signal.addEventListener('abort', abort, { once: true });
    editor.addEventListener('close', () => { own.abort(); lifetime.signal.removeEventListener('abort', abort); }, { once: true });
    if (zone) transitions = mountStairFields(editor, { zone, sceneId: map.id, campaignId: map.containerId, signal: own.signal, t });
    const body = editor.querySelector('[data-fields]');
    for (const [prefix, caption] of [['source', 'Departure region'], ['destination', 'Arrival region']]) {
      const controls = [...body.querySelectorAll(`input[name^=${prefix}]`)]; if (!controls.length) continue;
      const group = document.createElement('fieldset'); group.className = 'floor-shape-fields floor-shape-grid';
      const legend = document.createElement('legend'); legend.textContent = t(caption); group.append(legend);
      controls[0].closest('label').before(group); for (const control of controls) {
        control.step = 'any'; if (/Width|Height/.test(control.name)) control.min = '0.000001'; group.append(control.closest('label'));
      }
    }
    editor.querySelector('[name=name]').maxLength = 120;
  }
  void load().catch(error => { if (!lifetime.signal.aborted) showFormError(modal, error, t); });
  return modal;
}
