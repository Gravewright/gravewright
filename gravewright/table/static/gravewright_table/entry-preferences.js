import { openFormModal } from './form-modal.js';
import { HttpClient } from '/static/gravewright_modules/http-client.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { tableReady } from '/static/gravewright_modules/table-hooks.js';
import { mergePatch } from '/static/gravewright_web/vendor/datastar-1.0.3.js';

export function mountEntryPreferences(table, {renderingPreferences, conditionLayout, interfaceMode}) {
    // Nothing asks these pages anything on entering.
    if (!['gm', 'player'].includes(table.dataset.role) || table.dataset.detachedChat === 'true') { tableReady(); return () => {}; }
    const scope = new AbortController(), {signal} = scope, {t} = createTranslator();
    const http = new HttpClient(undefined, () => signal);
    const path = `/api/containers/${table.dataset.tableId}/entry-preferences`;
    const mode = table.querySelector('[data-interface-mode-choice]');
    let modal, loading = false;

    function open(dismissed = false, loadFailed = false) {
        if (signal.aborted) return;
        if (modal) { modal.focus(); return; }
        const preview = interfaceMode.beginPreview();
        let applied = false;
        mergePatch({_house: false});
        modal = openFormModal(t('Entry settings'), [
            {name: 'interfaceMode', label: t('Interface mode'), value: mode.value, options: [
                {value: 'gravewright', label: t('Gravewright Mode')},
                {value: 'classic', label: t('Classic Mode')},
            ]},
            {name: 'conditions', label: t('Condition style'), value: conditionLayout(), options: [
                {value: 'classic', label: t('On tokens (Classic)')},
                {value: 'gravewright', label: t('Grouped (Gravewright)')},
            ]},
            {name: 'quality', label: t('Quality'), value: renderingPreferences.current().name,
                options: [...table.querySelectorAll('[data-render-choice]')].map(button => ({
                    value: button.dataset.renderChoice, label: t(button.querySelector('strong').textContent),
                }))},
            {name: 'dismissed', type: 'checkbox', label: t('Do not show again when entering this table'), value: dismissed},
        ], async form => {
            const fields = form.elements;
            // The existing controls own persistence and notify their renderers.
            preview.setMode(fields.namedItem('interfaceMode').value);
            if (!preview.save()) {
                throw Error(t('Could not load or save interface preferences on this device.'));
            }
            const conditions = fields.namedItem('conditions').value;
            table.querySelector(`[data-condition-choice="${conditions}"]`).click();
            if (conditionLayout() !== conditions) throw Error(t('Could not save the change.'));
            table.querySelector(`[data-render-choice="${fields.namedItem('quality').value}"]`).click();
            fields.namedItem('interfaceMode').disabled = true;
            try { await http.post(path, {dismissed: fields.namedItem('dismissed').checked}); }
            catch { throw Error(t('Could not save entry settings. Please try again.')); }
            finally { fields.namedItem('interfaceMode').disabled = false; }
            applied = true;
        }, {key: 'entry-preferences', submitLabel: t('Apply')});
        modal.classList.add('entry-preferences-modal');
        const checkbox = modal.querySelector('[name=dismissed]');
        checkbox.parentElement.classList.add('entry-preferences-modal__remember');
        checkbox.parentElement.prepend(checkbox);
        if (loadFailed) {
            const error = modal.querySelector('[role=alert]');
            error.hidden = false; error.textContent = t('Could not load entry settings. Please try again.');
        }
        modal.addEventListener('close', () => { if (!applied) preview.rollback(); modal = undefined; if (!signal.aborted) tableReady(); }, {once: true});
        const modeChoice = modal.querySelector('[name=interfaceMode]');
        modeChoice.addEventListener('change', () => preview.setMode(modeChoice.value));
        modeChoice.focus();
    }

    async function load(force = false) {
        if (loading || signal.aborted) return;
        if (modal) { modal.focus(); return; }
        loading = true;
        try {
            const preference = await http.get(path, {cache: 'no-store'});
            if (force || !preference.dismissed) open(preference.dismissed);
        } catch { if (!signal.aborted) open(false, true); }
        finally { loading = false; table.dataset.onboardingReady = 'true'; if (!modal && !signal.aborted) tableReady(); }
    }
    for (const button of table.querySelectorAll('[data-entry-preferences-open],[data-campaign-help]')) {
        button.addEventListener('click', () => void load(true), {signal});
    }
    window.addEventListener('gravewright:access-revoked', () => { scope.abort(); modal?.close(true); }, {signal});
    void load();
    return () => { scope.abort(); modal?.close(true); };
}
