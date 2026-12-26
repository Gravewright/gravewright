/** Settings (installation owner): tabs, change tracking and saving without a restart. */
import { HttpClient } from '/static/gravewright_modules/http-client.js';

const http = new HttpClient();

function translate(text, values) {
  const translator = globalThis.gravewrightTranslator;
  return translator ? translator.t(text, values) : text.replace(/\{(\w+)\}/g, (_, name) => values?.[name] ?? '');
}

/** The value a field holds, in the form the server expects. */
export function fieldValue(kind, field) {
  if (kind === 'bool') return field.checked;
  if (kind === 'choice') return field.value;
  if (kind === 'domains') return field.value.split(/[\n,]/).map(line => line.trim()).filter(Boolean);
  return Number(field.value);
}

function initialValue(kind, field) {
  if (kind === 'bool') return field.dataset.initial === 'true';
  if (kind === 'choice') return field.dataset.initial;
  if (kind === 'domains') return field.dataset.initial.split('\n').filter(Boolean);
  return Number(field.dataset.initial);
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** Options whose value changed, plus values still read from .env so saving moves them here. */
export function changedOptions(root) {
  const changes = {};
  for (const option of root.querySelectorAll('[data-option]')) {
    const field = option.querySelector('[name]');
    const value = fieldValue(option.dataset.kind, field);
    if (option.dataset.source === 'env' || !same(value, initialValue(option.dataset.kind, field))) {
      changes[option.dataset.option] = value;
    }
  }
  return changes;
}

export function installationSettings(root) {
  const form = root.querySelector('[data-installation-form]');
  const alert = root.querySelector('[role=alert]'), status = root.querySelector('[role=status]');
  const tabs = [...root.querySelectorAll('[data-settings-tab]')];
  const events = new AbortController(), listen = { signal: events.signal };
  let busy = false;

  function select(tab, focus = false) {
    for (const other of tabs) {
      const active = other === tab;
      other.setAttribute('aria-selected', String(active));
      other.tabIndex = active ? 0 : -1;
      root.querySelector(`[data-settings-panel="${other.dataset.settingsTab}"]`).hidden = !active;
    }
    if (focus) tab.focus();
  }
  function say(element, text) { element.textContent = text; element.hidden = !text; }
  function clearErrors() {
    say(alert, ''); say(status, '');
    for (const field of root.querySelectorAll('[aria-invalid=true]')) field.removeAttribute('aria-invalid');
  }
  // Show what the server now holds: values, where they come from and the revision.
  function apply(description) {
    root.dataset.revision = String(description.revision);
    for (const options of Object.values(description.groups)) {
      for (const option of options) {
        const row = root.querySelector(`[data-option="${option.key}"]`);
        if (!row) continue;
        const field = row.querySelector('[name]');
        row.dataset.source = option.source;
        row.querySelector('.installation-settings__source')?.remove();
        if (option.kind === 'bool') { field.checked = option.value; field.dataset.initial = String(option.value); }
        else if (option.kind === 'domains') { field.value = option.value.join('\n'); field.dataset.initial = field.value; }
        else { field.value = String(option.value); field.dataset.initial = field.value; }
      }
    }
    const notice = root.querySelector('[data-obsolete-env]');
    if (notice) {
      notice.hidden = !description.obsoleteEnv.length;
      notice.querySelector('code').textContent = description.obsoleteEnv.join(', ');
    }
  }
  function discard() {
    for (const field of form.querySelectorAll('[name]')) {
      if (field.type === 'checkbox') field.checked = field.dataset.initial === 'true';
      else field.value = field.dataset.initial ?? field.value;
    }
    clearErrors();
  }
  function fail(error) {
    const details = error.details || {};
    const field = details.field && root.querySelector(`[data-option="${details.field}"] [name]`);
    if (field) {
      select(tabs.find(tab => tab.dataset.settingsTab === field.closest('[data-settings-panel]').dataset.settingsPanel));
      field.setAttribute('aria-invalid', 'true');
      field.focus();
    }
    say(alert, translate(details.message || error.message || 'Could not save the settings.',
      { minimum: details.minimum, maximum: details.maximum }));
  }

  for (const tab of tabs) {
    tab.addEventListener('click', () => select(tab), listen);
    tab.addEventListener('keydown', event => {
      const index = tabs.indexOf(tab);
      const next = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      select(tabs[(next + tabs.length) % tabs.length], true);
    }, listen);
  }
  form.addEventListener('input', () => say(status, ''), listen);
  form.addEventListener('reset', event => { event.preventDefault(); discard(); }, listen);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy) return;
    clearErrors();
    const invalid = [...form.querySelectorAll('input,select,textarea')].find(field => !field.checkValidity());
    if (invalid) {
      select(tabs.find(tab => tab.dataset.settingsTab === invalid.closest('[data-settings-panel]').dataset.settingsPanel));
      invalid.reportValidity();
      return;
    }
    const general = [...form.querySelectorAll('[data-general]')];
    const generalChanged = general.some(field => field.value !== field.dataset.initial);
    const languageChanged = form.elements.default_locale.value !== form.elements.default_locale.dataset.initial;
    const changes = changedOptions(root);
    if (!generalChanged && !Object.keys(changes).length) { say(status, translate('Nothing to save.')); return; }
    busy = true;
    form.setAttribute('aria-busy', 'true');
    try {
      if (generalChanged) {
        await http.post('/api/admin/settings/app', { app_name: form.elements.app_name.value.trim(),
          // The saved language may belong to a package that is missing now; keep it.
          ...(languageChanged ? { default_locale: form.elements.default_locale.value } : {}) });
        for (const field of general) field.dataset.initial = field.value;
      }
      if (Object.keys(changes).length) {
        apply(await http.post('/api/admin/configuration', { revision: Number(root.dataset.revision), changes }));
      }
      // A new default language changes the whole page.
      if (languageChanged) { location.reload(); return; }
      say(status, translate('Settings saved. They apply right away.'));
    } catch (error) {
      if (error.status === 409) {
        try { apply(await http.get('/api/admin/configuration')); } catch { /* the message below still applies */ }
        say(alert, translate('Settings were changed elsewhere. The page now shows them; review and save again.'));
      } else {
        fail(error);
      }
    } finally {
      busy = false;
      form.removeAttribute('aria-busy');
    }
  }, listen);
  return () => events.abort();
}
