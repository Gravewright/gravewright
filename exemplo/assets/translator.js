/* Offline bundle of the official host Translator adapter and lifetime helper.
 * Source: gravewright/modules/static/gravewright_modules/{i18n,lifetime}.js
 * Only ES module packaging changed for file:// preview. */
(()=>{
/** Stable SDK error code; callers should not branch on the display message. */
class ModuleError extends Error {
  constructor(code, message = code) {
    super(message);
    this.code = code;
    this.name = "GravewrightError";
  }
  code;
}
/**
 * Own cancellation and cleanup for a page, activation, or surface. Closing aborts
 * first and attempts every cleanup in reverse order, even if another one fails.
 */
class Lifetime {
  constructor(report = console.error) {
    this.report = report;
  }
  report;
  controller = new AbortController();
  signal = this.controller.signal;
  cleanups = [];
  closing;
  check() {
    if (this.signal.aborted) throw new ModuleError("stale_context");
  }
  onDispose = (cleanup) => {
    this.check();
    this.cleanups.push(cleanup);
  };
  /** Internal parent-child linkage can be released on every visual remount. */
  link(cleanup) {
    this.onDispose(cleanup);
    return () => {
      const index = this.cleanups.indexOf(cleanup);
      if (index >= 0) this.cleanups.splice(index, 1);
    };
  }
  close() {
    if (this.closing) return this.closing;
    this.controller.abort();
    const pending = [];
    for (const cleanup of this.cleanups.splice(0).reverse()) {
      try {
        const result = cleanup();
        if (result) pending.push(boundedCleanup(result).catch(this.report));
      } catch (error) {
        this.report(error);
      }
    }
    return this.closing = Promise.all(pending).then(() => {
    });
  }
  async wait(work, external) {
    // A caller abort is cancelled; owner disposal is stale_context. Neither rolls
    // back a mutation that has already committed on the server.
    this.check();
    const signal = external ? AbortSignal.any([this.signal, external]) : this.signal;
    if (signal.aborted) throw new ModuleError("cancelled");
    let cancel;
    const aborted = new Promise((_, reject) => {
      cancel = () => reject(new ModuleError(this.signal.aborted ? "stale_context" : "cancelled"));
      signal.addEventListener("abort", cancel, { once: true });
    });
    try {
      const value = await Promise.race([work(signal), aborted]);
      this.check();
      if (signal.aborted) throw new ModuleError("cancelled");
      return value;
    } finally {
      signal.removeEventListener("abort", cancel);
    }
  }
}
async function boundedCleanup(work) {
  let timer;
  try {
    await Promise.race([work, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new ModuleError("unavailable", "Module cleanup timed out")), 5e3);
    })]);
  } finally {
    clearTimeout(timer);
  }
}


// Translator's host adapter. Catalogs belong to the registering module and
// disappear with its lifetime; modules cannot replace the host or another module.
const catalogs = new Map();
const placeholder = /\{([A-Za-z_][A-Za-z0-9_.]*|\d+)\}/g;
const localePattern = /^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$/;
let initialText, initialLanguage = { id: 'en', messages: {} };
function language() {
  const config = typeof document !== 'undefined' && document.getElementById('gravewright-language');
  if (config && config.textContent !== initialText) {
    initialText = config.textContent;
    initialLanguage = JSON.parse(initialText);
  }
  const current = typeof window !== 'undefined' && window.gravewrightLocale;
  return current ? { id: current.id, messages: current.messages?.text ?? current.messages ?? {} } : initialLanguage;
}
function format(value, params) {
  return value.replace(placeholder, (match, key) => params && Object.hasOwn(params, key) ? String(params[key]) : match);
}
function names(value) { return [...value.matchAll(placeholder)].map(m => m[1]).sort().join('|'); }
function catalogChanged(namespace) {
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('gravewright:i18n-catalog', {detail:{namespace}}));
}

function createTranslator(namespace = 'gravewright', life) {
  const check = () => life?.check();
  const own = () => [...catalogs.get(namespace)?.values() ?? []];
  function lookup(key) {
    const { id, messages } = language();
    const available = own().reverse();
    for (const locale of [...new Set([id, id.split('-')[0], 'en'])]) {
      for (const catalog of available) if (Object.hasOwn(catalog[locale] ?? {}, key)) return catalog[locale][key];
    }
    if (namespace === 'gravewright') {
      if (Object.hasOwn(messages, key)) return messages[key];
      if (Object.hasOwn(messages, key.trim())) return key.replace(key.trim(), () => messages[key.trim()]);
    }
    return undefined;
  }
  return Object.freeze({
    get locale() { check(); return language().id; },
    t(key, params = {}) {
      check();
      if (typeof key !== 'string') throw new ModuleError('invalid_data');
      return format(lookup(key) ?? key, params);
    },
    has(key) { check(); return lookup(key) !== undefined; },
    number(value, options = {}) { check(); return new Intl.NumberFormat(language().id, options).format(value); },
    register(value) {
      check();
      if (!value || typeof value !== 'object' || Array.isArray(value) || !value.en) throw new ModuleError('invalid_data');
      const copy = Object.create(null);
      let count = 0;
      for (const [locale, messages] of Object.entries(value)) {
        if (!localePattern.test(locale) || !messages || typeof messages !== 'object' || Array.isArray(messages)) throw new ModuleError('invalid_data');
        copy[locale] = Object.create(null);
        for (const [key, text] of Object.entries(messages)) {
          if (++count > 15000 || !key.trim() || key.length > 12000 || typeof text !== 'string' || !text.trim() || text.length > 12000
              || typeof value.en[key] !== 'string' || names(text) !== names(value.en[key])) throw new ModuleError('invalid_data');
          copy[locale][key] = text;
        }
      }
      const token = {};
      if (!catalogs.has(namespace)) catalogs.set(namespace, new Map());
      catalogs.get(namespace).set(token, copy);
      catalogChanged(namespace);
      const dispose = () => {
        if (!catalogs.get(namespace)?.delete(token)) return;
        if (!catalogs.get(namespace)?.size) catalogs.delete(namespace);
        catalogChanged(namespace);
      };
      life?.onDispose(dispose);
      return dispose;
    },
    onChange(handler) {
      check();
      if (typeof handler !== 'function') throw new ModuleError('invalid_data');
      const callback = () => { if (!life?.signal.aborted) handler(language().id); };
      const catalogCallback = event => { if (event.detail?.namespace === namespace) callback(); };
      window.addEventListener('gravewright:locale', callback);
      window.addEventListener('gravewright:i18n-catalog', catalogCallback);
      const dispose = () => {
        window.removeEventListener('gravewright:locale', callback);
        window.removeEventListener('gravewright:i18n-catalog', catalogCallback);
      };
      life?.onDispose(dispose);
      return dispose;
    },
  });
}

window.createTranslator = createTranslator;
})();
