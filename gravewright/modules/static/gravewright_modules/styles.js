import { ModuleError } from './lifetime.js';

/**
 * api.styles.load and the .style() of everything a module adds. A style reaches only the
 * items it was given to: each file and each set of rules has a mark, items carry the marks
 * in data-gw-style, and the CSS is nested under its mark. The marks weigh more than the
 * table's own selectors, and rules written in .style() weigh more than files.
 */
const STATES = { hover: '&:hover', active: '&:active', focus: '&:focus-visible', disabled: '&:disabled' };
const invalid = message => { throw new ModuleError('invalid_data', message); };
const plain = value => !!value && typeof value === 'object' && [Object.prototype, null].includes(Object.getPrototypeOf(value));
const selector = (mark, weight) => `[data-gw-style~="${mark}"]${':not(#\\#)'.repeat(weight)}`;

// Comments, strings, addresses and :scope are read whole; a brace inside one opens nothing.
const TOKENS = new RegExp([
  String.raw`(?<comment>/\*[\s\S]*?(?:\*/|$))`,
  String.raw`(?<![\w-])url\(\s*(?:"(?<double>(?:\\[\s\S]|[^"\\])*)"|'(?<single>(?:\\[\s\S]|[^'\\])*)'|(?<bare>(?:\\[\s\S]|[^\\()"'\s])*))\s*\)`,
  String.raw`"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'`,
  String.raw`(?<scope>:scope(?![\w-]))`,
  String.raw`\\[\s\S]`,
  String.raw`(?<mark>[{};])`,
].join('|'), 'gi');
// Names of the whole page, which CSS does not accept inside another rule.
const SHARED = /^@(?:-webkit-)?(?:font-face|keyframes|property|counter-style|font-feature-values|font-palette-values)\b|^@layer[^{]*;$/i;

/** A stylesheet of the package, limited to what `within` selects. `base` is the file's address. */
export function scopeSheet(text, within, base) {
  const shared = [], own = [];
  let statement = '', depth = 0, at = 0;
  const finish = () => {
    const rule = statement.trim();
    statement = '';
    if (/^@import\b/i.test(rule)) invalid('A loaded style has no @import: load the other file too.');
    if (rule && !/^@(?:charset|namespace)\b/i.test(rule)) (SHARED.test(rule) ? shared : own).push(rule);
  };
  for (const match of text.matchAll(TOKENS)) {
    const { comment, scope, mark, double, single, bare } = match.groups;
    statement += text.slice(at, match.index);
    at = match.index + match[0].length;
    if (comment !== undefined) statement += ' ';
    else if (scope) statement += '&';
    else if (double ?? single ?? bare) statement += `url(${JSON.stringify(address(double ?? single ?? bare, base))})`;
    else if (mark === '}' && !depth) continue;
    else {
      statement += match[0];
      if (mark === '{') depth++;
      else if (mark === '}') depth--;
      if (mark && mark !== '{' && !depth) finish();
    }
  }
  statement += text.slice(at) + '}'.repeat(depth);
  finish();
  return [...shared, `${within} {\n${own.join('\n')}\n}`].join('\n');
}
function address(value, base) {
  const path = value.replace(/\\([\s\S])/g, '$1');
  if (path.startsWith('#')) return path;
  try { return new URL(path, base).href; } catch { return path; }
}

/** What .style({...}) adds to the rules an item already has; null takes one away. */
export function mergeRules(before, changes, where = '.style()') {
  const rules = { ...before };
  for (const [name, value] of Object.entries(changes)) {
    if (value === null) delete rules[name];
    else if (Object.hasOwn(STATES, name)) {
      if (!plain(value)) invalid(`${where}: "${name}" takes an object.`);
      if (Object.keys(value).some(key => Object.hasOwn(STATES, key))) invalid(`${where}: "${name}" takes CSS properties.`);
      rules[name] = mergeRules(rules[name], value, where);
    } else if (typeof value === 'string' || Number.isFinite(value)) rules[name] = String(value);
    else invalid(`${where}: "${name}" takes a text or a number.`);
  }
  return rules;
}
const property = name => name.startsWith('--') ? name : name.replace(/[A-Z]/g, letter => `-${letter.toLowerCase()}`);

/** The browser writes each declaration, so a value never leaves the property it was given to. */
function declarations(rules) {
  const lines = [];
  for (const [name, value] of Object.entries(rules)) {
    if (Object.hasOwn(STATES, name)) continue;
    const { style } = document.createElement('i'), important = /\s*!important\s*$/i;
    style.setProperty(property(name), value.replace(important, ''), important.test(value) ? 'important' : '');
    if (style.cssText) lines.push(style.cssText);
    else console.warn(`.style(): this browser does not know ${property(name)}: ${value}`);
  }
  for (const [name, inner] of Object.entries(STATES)) if (rules[name]) lines.push(`${inner} { ${declarations(rules[name])} }`);
  return lines.join(' ');
}

let count = 0;
/** One <style>, also in the windows of the browser its items were moved to. */
class Rules {
  constructor(text) { this.order = ++count; this.mark = `m${this.order}`; if (text) this.write(text(this.mark)); }
  nodes = new Map();
  write(text) { this.text = text; this.reach(document); for (const doc of this.nodes.keys()) this.reach(doc); }
  reach(doc) {
    if (this.closed) return;
    let node = this.nodes.get(doc);
    // A window that was just detached received copies of the page's styles.
    node ??= doc.querySelector(`style[data-gw-rules="${this.mark}"]`) ?? undefined;
    if (!node && this.text !== undefined) {
      node = doc.createElement('style');
      node.dataset.gwRules = this.mark;
      node.textContent = this.text;
      // The one loaded last wins, whichever file arrives first.
      const after = [...doc.querySelectorAll('style[data-gw-rules]')].find(other => Number(other.dataset.gwRules.slice(1)) > this.order);
      if (after) after.before(node); else doc.head.append(node);
    }
    this.nodes.set(doc, node);
    for (const old of this.nodes.keys()) if (old !== document && !old.defaultView) this.nodes.delete(old);
  }
  close() { this.closed = true; for (const node of this.nodes.values()) node?.remove(); this.nodes.clear(); }
}

/** The styles of one module: `load` is public, `look` and `card` serve the rest of the API. */
export function createStyles({ life, assets, report = () => {} }) {
  const files = new Map(), loaded = new WeakMap(), written = new Map();

  function load(path) {
    life.check();
    if (files.has(path)) return files.get(path);
    const base = assets.url(path), rules = new Rules(), only = new Look();
    const ready = assets.text(path).then(text => rules.write(scopeSheet(text, selector(rules.mark, 2), base)));
    ready.catch(error => report(error));
    const remove = () => { unlink(); if (files.get(path) === sheet) files.delete(path); rules.close(); };
    const unlink = life.link(remove);
    const sheet = Object.freeze({ path, ready, remove,
      applyTo(element) {
        life.check();
        if (element?.nodeType !== 1) invalid('applyTo takes an element.');
        only.paint(element);
        return element;
      } });
    loaded.set(sheet, rules);
    files.set(path, sheet);
    only.sheets.add(sheet);
    return sheet;
  }
  /** Equal rules share one <style>: a button on every message costs no more than one. */
  function share(rules) {
    if (!Object.keys(rules).length) return undefined;
    const key = JSON.stringify(rules), found = written.get(key) ?? { uses: 0, rules: new Rules(mark => `${selector(mark, 3)} { ${declarations(rules)} }`) };
    written.set(key, found);
    found.uses++;
    return { rules: found.rules, free() { if (!--found.uses) { found.rules.close(); written.delete(key); } } };
  }

  /** What .style() gave one item, for the elements that draw it now and later. */
  class Look {
    sheets = new Set();
    own = {};
    elements = new Set();
    paint = element => {
      const rules = [...this.sheets].map(sheet => loaded.get(sheet));
      if (this.shared) rules.push(this.shared.rules);
      if (!rules.length && !this.painted.has(element)) return;
      const marks = new Set((element.getAttribute('data-gw-style') ?? '').split(' ').filter(Boolean));
      for (const mark of this.painted.get(element) ?? []) marks.delete(mark);
      for (const row of rules) { marks.add(row.mark); row.reach(element.ownerDocument); }
      this.painted.set(element, rules.map(row => row.mark));
      if (marks.size) element.setAttribute('data-gw-style', [...marks].join(' ')); else element.removeAttribute('data-gw-style');
    };
    painted = new WeakMap();
    /** Keeps an element in this look until the function it answers is called. */
    dress(element) {
      this.elements.add(element);
      this.paint(element);
      return () => this.elements.delete(element);
    }
    set(given) {
      life.check();
      // Everything is read before anything changes.
      let sheets = new Set(this.sheets), own = this.own;
      for (const value of given) {
        if (value === null) { sheets = new Set(); own = {}; }
        else if (loaded.has(value)) sheets.add(value);
        else if (plain(value)) own = mergeRules(own, value);
        else invalid('.style() takes a style from api.styles.load, or an object with CSS properties.');
      }
      if (this.closed) return;
      const before = this.shared;
      Object.assign(this, { sheets, own, shared: share(own) });
      for (const element of this.elements) this.paint(element);
      before?.free();
    }
    close() { if (this.closed) return; this.closed = true; this.shared?.free(); this.elements.clear(); }
  }
  life.onDispose(() => { for (const { rules } of written.values()) rules.close(); written.clear(); });

  return {
    api: Object.freeze({ load }),
    look: () => new Look(),
    /** The file a card names; the message keeps its path and each reader's page loads it. */
    pathOf(style) { return loaded.has(style) ? style.path : invalid('The style of a card comes from api.styles.load.'); },
  };
}
/** The .style() of a reference: it answers the reference, so calls follow one another. */
export const styler = (look, handle) => (...given) => { look.set(given); return handle(); };
