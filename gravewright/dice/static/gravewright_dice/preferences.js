import { HttpClient } from '/static/gravewright_modules/http-client.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';

/** Shared GM palette, refreshed on reconnect and post-commit invalidation. */
export function mountDicePreferences(workspace, tray) {
    const abort = new AbortController(), { signal } = abort, t = createTranslator().t;
    const http = new HttpClient(undefined, () => signal);
    const endpoint = `/api/containers/${workspace.dataset.tableId}/dice-preferences`;
    const settings = workspace.querySelector('[data-dice-settings]');
    const form = settings?.querySelector('form'), group = form?.querySelector('fieldset');
    const choices = [...form?.querySelectorAll('[name=faces]') ?? []];
    const error = form?.querySelector('[data-dice-settings-error]');
    const status = form?.querySelector('[data-dice-settings-status]');
    const buttons = [...tray.querySelectorAll('[data-dice-faces]')];
    let state = JSON.parse(tray.dataset.palette), draftVersion = state.version;
    let dirty = false, saving = false, pending = null;
    function message(node, source) {
        if (!node) return;
        node.textContent = t(source); node.hidden = !source;
    }
    function render(reset = false) {
        for (const button of buttons) button.hidden = !state.faces.includes(button.dataset.diceFaces);
        if (reset || !dirty) {
            for (const choice of choices) choice.checked = state.faces.includes(choice.value);
            draftVersion = state.version; dirty = false;
        }
        if (group) group.disabled = saving;
        for (const button of form?.querySelectorAll('button') ?? []) button.disabled = saving;
    }
    async function read(reset = false) {
        try {
            const next = await http.get(endpoint);
            if (signal.aborted) return;
            if (next.version >= state.version) state = next;
            render(reset);
            return true;
        } catch {
            if (!signal.aborted) message(error, 'Could not load dice tray preferences.');
            return false;
        }
    }
    form?.addEventListener('change', () => { dirty = true; pending = null; message(status, ''); }, { signal });
    form?.querySelector('[data-dice-settings-reset]').addEventListener('click', () => {
        choices.forEach(choice => { choice.checked = true; });
        dirty = true; pending = null; message(status, '');
    }, { signal });
    form?.addEventListener('submit', async event => {
        event.preventDefault();
        if (saving) return;
        const faces = choices.filter(choice => choice.checked).map(choice => choice.value);
        if (!faces.length) { message(error, 'Choose at least one die from the available types.'); return; }
        pending ??= { faces, version: draftVersion, requestId: crypto.randomUUID() };
        saving = true; render(); message(error, ''); message(status, '');
        try {
            const next = await http.post(endpoint, pending);
            if (signal.aborted) return;
            if (next.version >= state.version) state = next;
            pending = null; render(true);
            message(status, 'Dice selection saved.');
        } catch (failure) {
            if (signal.aborted) return;
            if (failure.status === 409) {
                pending = null;
                if (await read(true)) message(error, 'Dice tray preferences changed. Review the current selection and try again.');
            } else message(error, 'Could not save dice tray preferences. Try again.');
        } finally {
            saving = false;
            if (!signal.aborted) render();
        }
    }, { signal });
    window.addEventListener('gravewright:api-event', event => {
        if (event.detail?.type === 'dice.preferences.changed' && event.detail.payload.tableId === workspace.dataset.tableId) void read();
    }, { signal });
    window.addEventListener('gravewright:connected', () => { void read(); }, { signal });
    render();
    return () => abort.abort();
}
