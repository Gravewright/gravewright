import { confirmRemoval, openFormModal } from '/static/gravewright_table/form-modal.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';

/** Native floor controls use the same commands and modal frame as system packages. */
export async function openSceneLevels(scene, isGM, api, report) {
  const translator = createTranslator(), t = (text, values) => translator.t(text, values);
  const state = await api.list({ sceneId: scene.id });
  const choices = [{ value: '', label: t('Base level') }, ...state.levels.map(level => ({ value: level.id, label: level.name }))];
  const modal = openFormModal(t('Scene levels'), [
    { name: 'level', label: t('Scene level'), value: state.selected ?? '', options: choices },
  ], form => api.select({ sceneId: scene.id, levelId: form.elements.level.value || null }), { key: 'scene-levels' });
  modal.classList.add('scene-levels-modal');
  if (!isGM) return modal;
  const selected = () => state.levels.find(level => level.id === modal.querySelector('[name=level]').value);
  const edit = level => {
    modal.close();
    const editor = openFormModal(t(level ? 'Edit level' : 'Create level'), [
      { name: 'name', label: t('Name'), value: level?.name ?? '', required: true },
      { name: 'bottom', label: t('Lower elevation'), type: 'number', value: level?.bottom ?? 3, required: true },
      { name: 'top', label: t('Upper elevation'), type: 'number', value: level?.top ?? 6, required: true },
      { name: 'visibility', label: t('Visibility'), value: level?.visibility ?? 'gm', options: [
        { value: 'gm', label: t('GM only') }, { value: 'players', label: t('Players') },
      ] },
    ], async form => {
      const payload = { sceneId: scene.id, expectedVersion: level?.version ?? state.version,
        name: form.elements.name.value, bottom: Number(form.elements.bottom.value), top: Number(form.elements.top.value),
        visibility: form.elements.visibility.value };
      if (level) await api.update({ ...payload, levelId: level.id });
      else await api.create(payload);
    }, { key: 'scene-level-editor' });
    for (const input of editor.querySelectorAll('input[type=number]')) input.step = 'any';
  };
  const buttons = [];
  for (const [label, action, needsSelection] of [
    ['Create level', () => edit(), false],
    ['Edit level', () => edit(selected()), true],
    ['Remove level', () => {
      const level = selected();
      confirmRemoval({ title: 'Remove level', name: level.name,
        text: 'Move this level’s objects and tokens to the destination and discard its fog, lighting, drawings and exploration?',
        fields: [{ name: 'destination', label: t('Destination level'), options: choices.filter(choice => choice.value !== level.id) }],
        action: async form => {
          await api.remove({ sceneId: scene.id, levelId: level.id, expectedVersion: level.version,
            destinationId: form.elements.destination.value || null, discardState: true });
          modal.close();
        } });
    }, true],
  ]) {
    const button = document.createElement('button'); button.type = 'button'; button.textContent = t(label);
    button.onclick = () => { try { Promise.resolve(action()).catch(report); } catch (error) { report(error); } };
    modal.querySelector('footer').insertBefore(button, modal.querySelector('[data-cancel]')); buttons.push({ button, needsSelection });
  }
  const update = () => { for (const { button, needsSelection } of buttons) button.disabled = needsSelection && !selected(); };
  modal.querySelector('[name=level]').addEventListener('change', update); update();
  return modal;
}
