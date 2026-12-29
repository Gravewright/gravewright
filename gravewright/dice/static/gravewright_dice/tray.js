// Native dice composition; formulas are evaluated by the authoritative server engine.
import { mergePatch, getPath } from '/static/gravewright_web/vendor/datastar-1.0.3.js';
import { detachWindow } from '/static/gravewright_table/window-controls.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { confirmRemoval } from '/static/gravewright_table/form-modal.js';
import { mountDicePreferences } from './preferences.js';
import { dicePresets, buildPreset } from './presets.js';
const tray = document.getElementById('dice-tray'), workspace = document.getElementById('table-workspace');
const t = createTranslator().t;
const abort = new AbortController(), { signal } = abort;
const stopPreferences = mountDicePreferences(workspace, tray);
const $ = s => tray.querySelector(s), field = n => $(`[name="${n}"]`);
const templates = Object.fromEntries(['term', 'history-entry', 'preset-choice', 'preset-field', 'saved-entry'].map(k => [k, document.getElementById('dice-' + k)]));
const clone = k => templates[k].content.firstElementChild.cloneNode(true);
const show = (el, yes) => { el.hidden = !yes; el.style.display = yes ? '' : 'none'; };
const storageKey = kind => `gravewright:dice-${kind}:${workspace.dataset.profileId}:${workspace.dataset.tableId}`;
function load(kind) { try {
    const v = JSON.parse(localStorage.getItem(storageKey(kind)) || '[]');
    return Array.isArray(v) ? v : [];
}
catch {
    return [];
} }
try { field('keepOpen').checked = localStorage.getItem(storageKey('keep-open')) === 'true'; } catch {}
let terms = [], selected = 0, tab = 'manual', minimized = false, historyOpen = false, busy = false, presetInvalid = false, popup;
let recent = load('history').filter(p => typeof p.expression === 'string' && typeof p.label === 'string').slice(0, 30);
let saved = load('presets').filter(p => typeof p.id === 'string' && typeof p.name === 'string' && typeof p.expression === 'string' && p.expression.length <= 512 && Number.isInteger(p.repeat) && p.repeat >= 1 && p.repeat <= 12).slice(0, 24);
let preset = dicePresets[0], values = Object.fromEntries(preset.fields.map(f => [f.key, f.initial])), prepared;
function error(text = '') { const el = $('.dice-tray__error'); el.textContent = t(text); show(el, !!text); }
function persist(kind, entries) { try {
    localStorage.setItem(storageKey(kind), JSON.stringify(entries));
    show($('[data-storage-error]'), false);
}
catch {
    if (kind === 'presets') {
        const el = $('[data-storage-error]');
        el.textContent = t('The browser could not save these presets.');
        show(el, true);
    }
} }
function formula() { presetInvalid = false; field('expression').value = terms.map(t => `${t.count}d${t.faces}${t.explode ? '!' : ''}${t.selection ? t.selection + t.selectedCount : ''}`).join(' + ') + (Number($('#dice-modifier').value) ? ` ${Number($('#dice-modifier').value) > 0 ? '+' : '-'} ${Math.abs(Number($('#dice-modifier').value))}` : ''); refresh(); }
function refresh() {
    const expression = field('expression').value.trim(), repeat = Number(field('repeat').value);
    for (const b of $('.dice-tray__actions').querySelectorAll('button'))
        b.disabled = busy || !expression || presetInvalid;
    field('customName').placeholder = field('label').value || t('My roll');
    $('[data-options-summary]').textContent = [repeat !== 1 ? t('{count} rolls', { count: repeat }) : '', field('label').value.trim()].filter(Boolean).join(' · ');
    $('[data-dice-action="save"]').disabled = !expression || !(field('customName').value.trim() || field('label').value.trim());
}
function pool() {
    const container = $('.dice-tray__pool');
    container.replaceChildren();
    show(container, terms.length > 0);
    terms.forEach((term, i) => {
        const el = clone('term'), select = el.querySelector('[data-term-select]');
        select.textContent = `${term.count}d${term.faces}${term.explode ? '!' : ''}${term.selection}${term.selection ? term.selectedCount : ''}`;
        select.classList.toggle('dice-tray__term--active', selected === i);
        select.setAttribute('aria-pressed', String(selected === i));
        select.dataset.termSelect = i;
        el.querySelector('[data-term-remove]').dataset.termRemove = i;
        for (const step of el.querySelectorAll('[data-term-step]')) {
            step.dataset.termIndex = i;
            step.setAttribute('aria-label', t(Number(step.dataset.termStep) < 0 ? 'Remove one d{faces}' : 'Add one d{faces}', { faces: term.faces }));
            step.disabled = Number(step.dataset.termStep) > 0 && term.count >= 99;
        }
        container.append(el);
    });
    const active = terms[selected];
    show($('.dice-tray__term-settings'), !!active);
    for (const n of ['count', 'selection', 'selectedCount', 'explode'])
        field(n).disabled = !active;
    if (active) {
        for (const n of ['count', 'selection', 'selectedCount'])
            field(n).value = active[n];
        field('explode').checked = active.explode;
        field('selectedCount').max = active.count;
        field('selectedCount').disabled = !active.selection;
        show($('[data-selected-count]'), !!active.selection);
    }
}
function add(faces) { if (faces !== 'F' && (!Number.isInteger(Number(faces)) || Number(faces) < 1 || Number(faces) > 1000)) {
    error('Choose between 1 and 1,000 faces.');
    return;
} const index = terms.findIndex(t => t.faces === faces); if (index >= 0) {
    selected = index;
    terms[index].count = Math.min(99, terms[index].count + 1);
}
else if (terms.length < 8) {
    terms.push({ faces, count: 1, selection: '', selectedCount: 1, explode: false });
    selected = terms.length - 1;
} error(); pool(); formula(); }
function chooseTab(next) {
    tab = next;
    tray.classList.toggle('dice-tray--presets', tab === 'presets');
    show($('.dice-presets'), tab === 'presets');
    show($('[data-dice-manual]'), tab === 'manual');
    for (const b of $('.dice-tray__tabs').children)
        b.setAttribute('aria-pressed', String(b.dataset.diceTab === tab));
    for (const input of $('.dice-presets__fields').querySelectorAll('input')) input.disabled = tab !== 'presets';
    pool();
    for (const input of $('[data-dice-manual]').querySelectorAll('input,select')) {
        if (tab === 'presets') input.disabled = true;
    }
    if (tab === 'manual') {
        $('#dice-faces').disabled = false;
        $('#dice-modifier').disabled = false;
    }
}
function apply(p) { presetInvalid = false; terms = []; selected = 0; $('#dice-modifier').value = 0; field('expression').value = p.expression; field('label').value = p.label; field('repeat').value = p.repeat ?? 1; error(); chooseTab(tab); refresh(); }
function history() { const list = $('.dice-tray__history'); list.replaceChildren(); show(list, historyOpen); $('[data-history-count]').textContent = recent.length; $('[data-dice-action="history"]').setAttribute('aria-expanded', String(historyOpen)); recent.forEach((p, i) => { const el = clone('history-entry'); el.querySelector('strong').textContent = p.label || p.expression; const small = el.querySelector('small'); small.textContent = `${p.repeat > 1 ? p.repeat + ' × ' : ''}${p.expression}`; show(small, !!p.label); el.querySelector('[data-history-use]').dataset.historyUse = i; el.querySelector('[data-history-remove]').dataset.historyRemove = i; list.append(el); }); if (!recent.length) {
    const li = document.createElement('li');
    li.setAttribute('data-v-gwdice', '');
    li.textContent = t('Your rolls will appear here.');
    list.append(li);
} }
function preview(update = true) {
    try {
        prepared = buildPreset(preset, values);
        show($('.dice-presets__error'), false);
        if (update) apply(prepared);
    } catch (e) {
        prepared = null;
        $('.dice-presets__error').textContent = t(e.message);
        show($('.dice-presets__error'), true);
        if (update) presetInvalid = true;
    }
    refresh();
}
function choosePreset(id, update = true) { preset = dicePresets.find(p => p.id === id); values = Object.fromEntries(preset.fields.map(f => [f.key, f.initial])); for (const b of $('.dice-presets__choices').children)
    b.setAttribute('aria-pressed', String(b.dataset.preset === id)); const fields = $('.dice-presets__fields'); fields.replaceChildren(); for (const f of preset.fields) {
    const el = clone('preset-field');
    el.querySelector('span').textContent = f.label;
    const input = el.querySelector('input');
    Object.assign(input, { min: f.min, max: f.max, value: values[f.key], disabled: tab !== 'presets' });
    input.dataset.presetField = f.key;
    fields.append(el);
} preview(update); }
function savedList() { const list = $('[data-saved-list]'); list.replaceChildren(); $('[data-saved-count]').textContent = saved.length; saved.forEach((p, i) => { const el = clone('saved-entry'); el.querySelector('strong').textContent = p.name; el.querySelector('small').textContent = `${p.repeat > 1 ? p.repeat + ' × ' : ''}${p.expression}`; const [use, remove] = el.querySelectorAll('button'); use.dataset.savedUse = i; remove.dataset.savedRemove = i; remove.setAttribute('aria-label', t('Delete preset {name}', { name: p.name })); list.append(el); }); }
function save() { const name = field('customName').value.trim() || field('label').value.trim(), expression = field('expression').value.trim(), repeat = Number(field('repeat').value); if (!name || !expression || !Number.isInteger(repeat) || repeat < 1 || repeat > 12)
    return; const item = { id: saved.find(p => p.name === name)?.id || crypto.randomUUID(), name, expression, repeat }; saved = [item, ...saved.filter(p => p.id !== item.id)].slice(0, 24); persist('presets', saved); field('customName').value = ''; savedList(); refresh(); }
function setBusy(value) { busy = value; $('fieldset').disabled = value; tray.setAttribute('aria-busy', String(value)); $('[data-roll-label]').textContent = value ? t('Rolling…') : t('Roll'); refresh(); }
// Only the submitted roll fields participate; preset drafts have their own validation.
function roll(visibility) { if (busy || presetInvalid) return;
    for (const name of ['expression', 'repeat', 'label']) {
        if (!field(name).checkValidity()) {
            if (name !== 'expression') $('.dice-tray__more').open = true;
            field(name).reportValidity();
            return;
        }
    } const entry = { expression: field('expression').value.trim(), label: field('label').value.trim(), repeat: Number(field('repeat').value) }; error(); setBusy(true); window.gravewrightRealtime.roll({ ...entry, visibility }).then(() => { recent = [entry, ...recent.filter(p => p.expression !== entry.expression || p.label !== entry.label || (p.repeat ?? 1) !== entry.repeat)].slice(0, 30); persist('history', recent); history(); if (!field('keepOpen').checked) window.gravewrightDice.close(); }).catch(e => error(e.message)).finally(() => setBusy(false)); }
tray.addEventListener('submit', e => { e.preventDefault(); roll('public'); }, { signal });
tray.addEventListener('input', e => { const el = e.target;
    if (el.name === 'keepOpen') {
        try { localStorage.setItem(storageKey('keep-open'), String(el.checked)); }
        catch { error('Could not save the change.'); }
        return;
    }
    if (el.dataset.presetField) {
    values[el.dataset.presetField] = el.valueAsNumber;
    preview();
    return;
} if (['count', 'selection', 'selectedCount', 'explode'].includes(el.name) && terms[selected]) {
    terms[selected][el.name] = el.name === 'explode' ? el.checked : el.name === 'selection' ? el.value : Number(el.value);
    if (el.name === 'count') terms[selected].selectedCount = Math.min(terms[selected].selectedCount, terms[selected].count);
    pool();
    formula();
}
else if (el.id === 'dice-modifier')
    formula();
else {
    if (el.name === 'expression') {
        presetInvalid = false;
        terms = []; selected = 0; $('#dice-modifier').value = 0; pool();
    }
    refresh();
} }, { signal });
tray.addEventListener('click', e => { const b = e.target.closest('button'); if (!b || b.disabled || busy && b.closest('fieldset'))
    return; const d = b.dataset; if (d.diceFaces)
    add(d.diceFaces);
else if (d.diceTab)
    chooseTab(d.diceTab);
else if (d.termStep !== undefined) {
    const index = Number(d.termIndex), step = Number(d.termStep);
    terms[index].count = Math.min(99, terms[index].count + step);
    if (terms[index].count <= 0) terms.splice(index, 1);
    else terms[index].selectedCount = Math.min(terms[index].selectedCount, terms[index].count);
    selected = Math.min(index, terms.length - 1);
    pool(); formula();
    const next = $(`[data-term-index="${selected}"][data-term-step="${step}"]`);
    (next && !next.disabled ? next : $('[data-dice-action="clear"]')).focus();
}
else if (d.termSelect !== undefined) {
    selected = Number(d.termSelect);
    pool();
    $('.dice-tray__term-settings').open = true;
    field('count').focus();
}
else if (d.termRemove !== undefined) {
    terms.splice(Number(d.termRemove), 1);
    selected = 0;
    pool();
    formula();
}
else if (d.preset)
    choosePreset(d.preset);
else if (d.historyUse !== undefined)
    apply(recent[Number(d.historyUse)]);
else if (d.historyRemove !== undefined) {
    recent.splice(Number(d.historyRemove), 1);
    persist('history', recent);
    history();
}
else if (d.savedUse !== undefined) {
    const p = saved[Number(d.savedUse)];
    apply({ ...p, label: p.name });
}
else if (d.savedRemove !== undefined) {
    const preset = saved[Number(d.savedRemove)];
    confirmRemoval({ title: t('Delete preset {name}', { name: preset.name }), name: preset.expression, owner: tray, action: () => {
        saved = saved.filter(row => row.id !== preset.id);
        persist('presets', saved);
        savedList();
    } });
}
else {
    const actions = { custom: () => add($('#dice-faces').value), clear: () => { terms = []; selected = 0; $('#dice-modifier').value = 0; field('repeat').value = 1; field('label').value = ''; pool(); formula(); error(); }, minimize: () => { minimized = !minimized; show($('form'), !minimized); }, close: () => window.gravewrightDice.close(), detach: () => window.gravewrightDice.detach(), history: () => { historyOpen = !historyOpen; history(); }, save, gm: () => roll('gm') };
    actions[d.diceAction]?.();
} }, { signal });
window.gravewrightDice = {
    toggle() { if (popup && !popup.closed) {
        popup.focus();
        return;
    } if (!getPath('_diceOpen')) {
        minimized = false;
        show($('form'), true);
        refresh(); history();
    } mergePatch({ _diceOpen: !getPath('_diceOpen') });
        requestAnimationFrame(() => tray.dispatchEvent(new Event('focusin', { bubbles: true })));
    },
    close() { mergePatch({ _diceOpen: false }); popup?.close(); },
    detach() { if (popup && !popup.closed) {
        popup.focus();
        return;
    } minimized = false; show($('form'), true); popup = detachWindow(tray, 'dice-' + workspace.dataset.tableId, t('Dice tray'), {width:420,height:700}); }
};
window.addEventListener('pagehide', event => { if (!event.persisted) { popup?.close(); abort.abort(); stopPreferences(); } });
for (const p of dicePresets) {
    const el = clone('preset-choice');
    el.dataset.preset = p.id;
    el.querySelector('span').textContent = p.name;
    $('.dice-presets__choices').append(el);
}
choosePreset(preset.id, false);
chooseTab('manual');
refresh();
history();
savedList();
