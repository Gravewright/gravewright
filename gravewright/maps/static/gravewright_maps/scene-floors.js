import { confirmRemoval, openFormModal } from '/static/gravewright_table/form-modal.js';
import { layersBelow, canContain, alignedPosition } from './map-layers.js';
import { openFloorOpenings } from './scene-floor-openings.js';
import { openStairs } from './scene-stairs.js';

/** Floor relationships belong to the same maps that the scene directory edits. */
export function createFloorActions({ maps, current, players, command, createMap, refresh, navigate, signal, t }) {
  let modal;
  const hasFloor = map => Boolean(map?.floor && Number.isFinite(map.floor.bottom));
  const root = map => hasFloor(map) ? maps().find(row => row.id === map.parentId) : map;
  const children = base => maps().filter(row => row.parentId === base?.id && hasFloor(row));
  const bottom = base => Math.max(3, ...children(base).map(row => row.floor.top));
  function track(editor) {
    modal?.close(); modal = editor;
    editor.addEventListener('close', () => { if (modal === editor) modal = undefined; }, { once: true });
    return editor;
  }
  function bounds(value = {}) {
    return [
      { name: 'bottom', label: t('Lower elevation'), type: 'number', value: value.bottom ?? 3, required: true },
      { name: 'top', label: t('Upper elevation'), type: 'number', value: value.top ?? 6, required: true },
      { name: 'offsetX', label: t('Alignment X (base map px)'), type: 'number', value: value.offsetX ?? 0, required: true },
      { name: 'offsetY', label: t('Alignment Y (base map px)'), type: 'number', value: value.offsetY ?? 0, required: true },
    ];
  }
  function value(form) {
    const result = Object.fromEntries(['bottom', 'top', 'offsetX', 'offsetY'].map(key => [key, Number(form.elements[key].value)]));
    if (!Object.values(result).every(Number.isFinite) || result.bottom >= result.top) throw Error(t('The upper elevation must be greater than the lower elevation.'));
    return result;
  }
  function form(title, fields, save, submitLabel = t('Save')) {
    const editor = track(openFormModal(t(title), fields, async form => {
      try { await save(form); await refresh(); }
      catch (error) { await refresh(); throw Error(t(error.message)); }
    }, { key: 'scene-floor', submitLabel }));
    for (const input of editor.querySelectorAll('input[type=number]')) input.step = 'any';
    return editor;
  }
  function configure(map, base = root(map)) {
    const excluded = new Set([map.id, ...layersBelow(maps(), map.id)]);
    const parents = maps().filter(row => !excluded.has(row.id) && !hasFloor(row) && canContain(maps(), row.id, map.id));
    const selected = parents.find(row => row.id === base?.id) || parents.find(row => row.id === map.parentId) || parents[0];
    const low = bottom(selected), versions = new Map(parents.map(row => [row.id, row.version]));
    const editor = form(hasFloor(map) ? 'Floor settings' : 'Configure as floor', [
      { name: 'parent', label: t('Base map'), options: parents.map(row => ({ value: row.id, label: row.name })), value: selected?.id, required: true },
      ...bounds(hasFloor(map) ? map.floor : { bottom: low, top: low + 3 }),
    ], async form => {
      await command('floor', { mapId: map.id, parentId: form.elements.parent.value,
        expectedVersion: map.version, expectedParentVersion: versions.get(form.elements.parent.value), floor: value(form) });
    });
    editor.querySelector('[type=submit]').disabled = !parents.length;
    return editor;
  }
  function add(map) {
    const base = root(map), low = bottom(base);
    const eligible = maps().filter(row => row.id !== base.id && !hasFloor(row) && canContain(maps(), base.id, row.id));
    const editor = form('Add floor', [
      { name: 'method', label: t('Map'), value: eligible.length ? 'existing' : 'new', options: [
        { value: 'existing', label: t('Use existing map') }, { value: 'new', label: t('Create map') },
      ] },
      { name: 'map', label: t('Existing map'), options: eligible.map(row => ({ value: row.id, label: row.name })), required: true },
      ...bounds({ bottom: low, top: low + 3 }),
    ], async form => {
      const floor = value(form);
      if (form.elements.method.value === 'new') {
        editor.close(); createMap(base, floor); return;
      }
      const selected = eligible.find(row => row.id === form.elements.map.value);
      await command('floor', { mapId: selected.id, parentId: base.id,
        expectedVersion: selected.version, expectedParentVersion: base.version, floor });
    });
    const update = () => {
      const input = editor.querySelector('[name=map]'), existing = editor.querySelector('[name=method]').value === 'existing';
      input.disabled = !existing; input.closest('label').hidden = !existing;
      editor.querySelector('[type=submit]').disabled = existing && !eligible.length;
    };
    editor.querySelector('[name=method]').onchange = update; update();
    return editor;
  }
  function unlink(map) {
    return track(confirmRemoval({ title: 'Remove floor relationship', name: map.name,
      text: 'Keep this map and its contents as an ordinary submap?', submitLabel: 'Remove relationship',
      action: async () => {
        try { await command('floor', { mapId: map.id, parentId: map.parentId, expectedVersion: map.version, floor: null }); }
        catch (error) { throw Error(t(error.message)); }
        finally { await refresh(); }
      } }));
  }
  async function transfer(destination) {
    const source = current(), base = root(source);
    if (!source || source.id === destination.id || base?.id !== root(destination)?.id) return;
    const response = await fetch(`/api/containers/${source.containerId}/maps/${source.id}/tokens`, { cache: 'no-store', signal });
    if (!response.ok) throw Error(t('Could not load scene.'));
    const state = await response.json(); signal.throwIfAborted();
    if (current()?.id !== source.id || (current()?.levelId ?? null) !== (state.levelId ?? null)) throw Error(t('The scene level changed. Open the action again.'));
    const tokens = state.tokens.filter(row => !row.crossLevel && !row.locked);
    if (!tokens.length) throw Error(t('No tokens available on this level.'));
    const picked = window.gravewrightTokenSelection || [], anchor = tokens.find(row => picked.includes(row.id)) || tokens[0];
    const position = alignedPosition(source, destination, base, anchor);
    const editor = form('Transfer tokens', [
      { name: 'gridX', label: t('Grid X'), type: 'number', value: position.x, required: true },
      { name: 'gridY', label: t('Grid Y'), type: 'number', value: position.y, required: true },
    ], async form => {
      if (current()?.id !== source.id || (current()?.levelId ?? null) !== (source.levelId ?? null)) throw Error(t('The scene level changed. Open the action again.'));
      const ids = [...form.querySelectorAll('[name=tokens]:checked')].map(input => input.value);
      if (!ids.length) throw Error(t('Select one or more objects.'));
      await window.gravewright.tokens.transfer({ mapId: source.id, destinationSceneId: destination.id, destinationLevelId: null,
        tokens: tokens.filter(row => ids.includes(row.id)).map(row => ({ id: row.id, expectedVersion: row.version })),
        gridX: Number(form.elements.gridX.value), gridY: Number(form.elements.gridY.value), formation: 'preserve',
        followUsers: [...form.querySelectorAll('[name=followers]:checked')].map(input => input.value) });
    }, t('Transfer tokens'));
    const heading = document.createElement('strong'); heading.textContent = destination.name; heading.translate = false;
    editor.querySelector('[data-fields]').prepend(heading);
    checklist(editor, 'Tokens', 'tokens', tokens.map(row => ({ id: row.id, name: row.name || row.id })), picked);
    if (destination.visibility === 'players') checklist(editor, 'Players following the transfer', 'followers', players());
    let edited = false;
    for (const name of ['gridX', 'gridY']) editor.querySelector(`[name=${name}]`).oninput = () => { edited = true; };
    editor.addEventListener('change', event => {
      if (edited || event.target.name !== 'tokens') return;
      const ids = [...editor.querySelectorAll('[name=tokens]:checked')].map(input => input.value), first = tokens.find(row => ids.includes(row.id));
      if (!first) return;
      const at = alignedPosition(source, destination, base, first);
      editor.querySelector('[name=gridX]').value = at.x; editor.querySelector('[name=gridY]').value = at.y;
    });
  }
  function checklist(editor, label, name, rows, selected = []) {
    const fieldset = document.createElement('fieldset'); fieldset.className = 'scene-floor-choices';
    const legend = document.createElement('legend'); legend.textContent = t(label); fieldset.append(legend);
    for (const row of rows) {
      const line = document.createElement('label'), input = document.createElement('input'), text = document.createElement('span');
      input.type = 'checkbox'; input.name = name; input.value = row.id; input.checked = selected.includes(row.id);
      text.textContent = row.name; text.translate = false; line.append(input, text); fieldset.append(line);
    }
    editor.querySelector('[data-fields]').append(fieldset);
  }
  function legacy(map) {
    return form('View existing floor', [{ name: 'level', label: t('Scene floor'), value: map.levelId || '', options: [
      { value: '', label: t('Base level') }, ...(map.sceneLevels || []).map(row => ({ value: row.id, label: row.name })),
    ] }], async form => {
      await window.gravewright.levels.select({ sceneId: map.id, levelId: form.elements.level.value || null });
      await refresh(); await navigate(maps().find(row => row.id === map.id));
    }, t('View scene'));
  }
  function convert(map) {
    return track(confirmRemoval({ title: 'Convert existing levels to maps', name: `${map.name} (${map.sceneLevels?.length || 0})`,
      text: 'Each existing level becomes a map inside this scene. Objects, tokens, cards and environment settings are preserved. The old level entries are removed.',
      submitLabel: 'Convert', action: async () => {
        try { await command('convert-levels', { mapId: map.id, expectedVersion: map.version }); }
        catch (error) { throw Error(t(error.message)); }
        finally { await refresh(); }
      } }));
  }
  signal.addEventListener('abort', () => modal?.close(true), { once: true });
  return { add, configure, unlink, transfer, legacy, convert,
    openings: map => track(openFloorOpenings(map, { command, refresh, signal, t })),
    stairs: map => track(openStairs(map, { maps, command, refresh, signal, t })),
    canTransfer: map => current() && current().id !== map.id && root(current())?.id === root(map)?.id };
}
