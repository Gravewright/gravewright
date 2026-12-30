import { Lifetime, ModuleError } from './lifetime.js';
import { iconElement, iconUrl, make } from './elements.js';
import { FRONTEND_CONTRACT } from './frontend-contract.js';
import { styler } from './styles.js';
import { Quota, readButton, readHandler, readSection, readTypes, reaches } from './commands.js';

// What a module draws itself and may style.
const DRAWN = new Set(['button', 'menu', 'section', 'tab', 'replace']);

/**
 * The parts of the table modules add to. An area ("sheet", "chat"...) has instances:
 * every open sheet is one, the chat panel is the only one of its area. A contribution
 * made to an area applies to the instances open now and to those opened later; one made
 * to an instance ends with it. Every contribution ends with the module that made it.
 *
 * An instance is { area, element, ... }, with these optional parts:
 *   type        document type that `types` is compared with; ready() may be what finds it
 *   system      package id preferred when several modules replace the area
 *   readOnly    nobody may add controls to it (a presented document)
 *   end         buttons go to the end of the element, for one without a header
 *   bar(node)   places the button bar itself
 *   cover(on)   told whether a module replaces the content, first when modules are ready
 *   ready()     what must be read before modules see the instance
 *   describe(module, life)  fields of the object modules receive
 *   subject(view)           what `run` and `when` receive
 */
export class Areas {
  constructor({ role = 'player', report = () => {}, chosen = () => undefined, shared = {} } = {}) {
    Object.assign(this, { role, report, chosen, shared });
  }
  areas = new Map();
  started = false;
  /** The modules of this table have started, or could not: the VTT's own content may be drawn. */
  start() {
    this.started = true;
    this.resettle();
  }
  area(name) {
    let area = this.areas.get(name);
    if (!area) this.areas.set(name, area = { instances: new Set(), contributions: new Set() });
    return area;
  }

  attach(instance) {
    const area = this.area(instance.area);
    Object.assign(instance, { views: new Map(), mounts: new Map(), quotas: new Map(), failed: new WeakSet(), layout: instance.element && new Layout(instance) });
    area.instances.add(instance);
    for (const contribution of [...area.contributions]) this.mount(contribution, instance);
    this.settle(instance);
    return instance;
  }
  detach(instance) {
    const area = this.area(instance.area);
    if (!area.instances.delete(instance)) return;
    for (const [contribution, life] of [...instance.mounts]) {
      if (contribution.kind === 'close' && !life.signal.aborted && life.shown) this.call(contribution, instance);
    }
    for (const life of instance.mounts.values()) void life.close();
    instance.mounts.clear();
    for (const contribution of [...area.contributions]) if (contribution.only === instance) contribution.remove();
    instance.layout?.clear();
    instance.closed?.();
  }
  find(name, test = () => true) { return [...this.area(name).instances].filter(test); }

  add(module, name, kind, spec, only) {
    module.life.check();
    if (only && !this.area(name).instances.has(only)) throw new ModuleError('stale_context');
    const area = this.area(name), contribution = { module, kind, spec, only, order: ++this.count, look: DRAWN.has(kind) ? module.styles.look() : undefined };
    area.contributions.add(contribution);
    const remove = () => {
      if (!area.contributions.delete(contribution)) return;
      unlink();
      contribution.look?.close();
      for (const instance of area.instances) {
        const life = instance.mounts.get(contribution);
        instance.mounts.delete(contribution);
        void life?.close();
        if (kind === 'replace') this.settle(instance);
      }
    };
    const unlink = module.life.link(remove);
    contribution.remove = remove;
    // A roll already on the screen is not new to whoever asks for rolls later.
    if (kind === 'roll') return contribution;
    for (const instance of only ? [only] : area.instances) {
      this.mount(contribution, instance);
      if (kind === 'replace') this.settle(instance);
    }
    return contribution;
  }
  count = 0;

  applies({ kind, spec, only }, instance) {
    if (only && only !== instance) return false;
    if (spec.types && !spec.types.has(instance.type)) return false;
    const role = instance.readOnly && this.role !== 'streamer' ? 'player' : this.role;
    if (kind === 'button') return !instance.readOnly && reaches(spec.for, role);
    if (kind === 'section') return reaches(spec.for, role, false);
    return true;
  }
  /** `types` cannot be compared yet. The document is read, and what asked for its type is mounted then. */
  untyped({ spec, only }, instance) {
    if (!spec.types || instance.type !== undefined || !instance.ready || instance.identified || only && only !== instance) return false;
    instance.identifying ??= instance.ready().then(() => { instance.prepared = true; }, error => this.report(error)).then(() => {
      instance.identified = true;
      const { instances, contributions } = this.area(instance.area);
      if (!instances.has(instance)) return;
      for (const contribution of [...contributions]) if (contribution.spec.types && !instance.mounts.has(contribution)) this.mount(contribution, instance);
      this.settle(instance);
    });
    return true;
  }
  mount(contribution, instance) {
    if (this.untyped(contribution, instance)) return;
    // Which module replaces the content depends on all of them; see settle().
    if (contribution.kind === 'replace' || !this.applies(contribution, instance)) return;
    this.open(contribution, instance);
  }
  open(contribution, instance) {
    const { module, kind } = contribution, life = new Lifetime(error => this.report(error, module));
    instance.mounts.set(contribution, life);
    const show = () => {
      if (life.signal.aborted) return;
      life.shown = true;
      this.show[kind]?.call(this, contribution, instance, life);
    };
    const failed = error => {
      if (life.signal.aborted) return;
      void life.close();
      instance.mounts.delete(contribution);
      this.report(error, module);
      if (kind === 'replace') { instance.failed.add(contribution); this.settle(instance); }
    };
    try {
      if (!instance.ready || instance.prepared) { show(); return; }
      instance.ready().then(() => { instance.prepared = true; show(); }).catch(failed);
    } catch (error) { failed(error); }
  }

  /** Runs a module's function; what it returns, when a function, is its cleanup. */
  render(life, work) {
    const result = work();
    const keep = cleanup => { if (typeof cleanup !== 'function') return; if (life.signal.aborted) cleanup(); else life.onDispose(cleanup); };
    if (result && typeof result.then === 'function') return result.then(keep);
    keep(result);
  }
  call({ module, spec }, instance) {
    try { Promise.resolve(spec.run(this.view(module, instance))).catch(error => this.report(error, module)); }
    catch (error) { this.report(error, module); }
  }
  show = {
    open({ spec, module }, instance, life) {
      const work = this.render(life, () => spec.run(this.view(module, instance)));
      work?.catch(error => this.report(error, module));
    },
    button(contribution, instance, life) {
      const { module, spec } = contribution, bar = instance.layout.part('bar'), doc = instance.element.ownerDocument;
      const button = make(doc, 'button', { type: 'button', class: 'gw-area__button', 'data-module': module.id });
      button.addEventListener('click', event => {
        event.preventDefault();
        void module.act(() => spec.run(this.subject(module, instance)), button);
      });
      const draw = () => {
        paintButton(button, spec, module);
        button.hidden = !this.wanted(contribution, instance);
        instance.layout.fit('bar');
      };
      const before = [...bar.children].find(other => other.gravewrightOrder > contribution.order);
      button.gravewrightOrder = contribution.order;
      bar.insertBefore(button, before ?? null);
      life.redraw = draw;
      life.onDispose(contribution.look.dress(button));
      draw();
      life.onDispose(() => { button.remove(); instance.layout.fit('bar'); });
    },
    section({ module, spec, look }, instance, life) {
      const place = instance.layout.part(spec.position), doc = instance.element.ownerDocument;
      const root = make(doc, 'div', { class: 'gw-area__content' });
      const section = make(doc, 'section', { class: 'gw-area__section', 'data-module': module.id });
      if (spec.title) section.append(make(doc, 'h3', {}, spec.title));
      section.append(root); place.append(section);
      life.onDispose(look.dress(section));
      life.onDispose(() => { section.remove(); instance.layout.fit(spec.position); });
      return this.contain(life, module, () => spec.render(root, this.view(module, instance)));
    },
    roll(contribution, instance, life) {
      if (instance.rolled) this.show.open.call(this, contribution, instance, life);
    },
    /** A card of this module whose message names a stylesheet of the package. */
    card({ module }, instance) {
      const { card, element } = instance;
      if (card?.module === module.id && card.style) module.styles.api.load(card.style).applyTo(element);
    },
    tab({ module, spec, look }, instance, life) {
      const root = instance.layout.addTab(spec.title, module.id);
      life.onDispose(look.dress(root));
      life.onDispose(() => instance.layout.removeTab(root));
      return this.contain(life, module, () => spec.render(root, this.view(module, instance)));
    },
    replace(contribution, instance, life) {
      const { module, spec } = contribution, root = instance.layout.replace(module.id);
      life.onDispose(contribution.look.dress(root));
      life.onDispose(() => instance.layout.restore(root));
      const failed = error => {
        instance.failed.add(contribution);
        instance.mounts.delete(contribution);
        void life.close();
        this.report(error, module);
        this.settle(instance);
      };
      // The VTT's own content comes back when the replacement cannot be drawn.
      this.render(life, () => spec.render(root, this.view(module, instance)))?.catch(failed);
    },
  };
  /** A section or tab that fails to draw goes away; the rest of the module stays. */
  contain(life, module, work) {
    const failed = error => { if (!life.signal.aborted) { this.report(error, module); void life.close(); } };
    try { this.render(life, work)?.catch(failed); } catch (error) { failed(error); }
  }

  /** Keeps one replacement: the GM's choice, then the table's system, then the only candidate. */
  settle(instance) {
    const replacements = [...this.area(instance.area).contributions].filter(({ kind }) => kind === 'replace');
    // A choice made before the type is known would draw one replacement and then another.
    if (replacements.some(contribution => this.untyped(contribution, instance))) return;
    const candidates = replacements.filter(contribution => !instance.failed.has(contribution) && this.applies(contribution, instance));
    const by = id => id && candidates.find(({ module }) => module.id === id);
    const only = new Set(candidates.map(({ module }) => module.id)).size === 1 ? candidates[0] : undefined;
    const next = by(this.chosen(instance.area)) ?? by(instance.system) ?? only;
    const current = [...instance.mounts].find(([contribution]) => contribution.kind === 'replace');
    if (current?.[0] !== next) {
      if (current) { instance.mounts.delete(current[0]); void current[1].close(); }
      if (next) this.open(next, instance);
      // It failed at once, and what to show instead is already decided.
      if (next && !instance.mounts.has(next)) return;
    }
    if (!this.started || instance.replaced === !!next) return;
    instance.replaced = !!next;
    try { Promise.resolve(instance.cover?.(!!next)).catch(this.report); } catch (error) { this.report(error); }
  }
  resettle() { for (const { instances } of this.areas.values()) for (const instance of instances) this.settle(instance); }
  /** Modules able to replace each area now, for the GM's choice. */
  candidates() {
    const result = {};
    for (const [name, { contributions }] of this.areas) {
      const ids = new Set([...contributions].filter(row => row.kind === 'replace').map(row => row.module.id));
      if (ids.size) result[name] = [...ids];
    }
    return result;
  }

  wanted({ module, spec }, instance) {
    if (!spec.when) return true;
    try { return !!spec.when(this.subject(module, instance)); }
    catch (error) { this.report(error, module); return false; }
  }
  /** The document changed: buttons decide again and onChange is told. */
  changed(instance, detail) {
    for (const [contribution, life] of [...instance.mounts]) {
      if (life.redraw) life.redraw();
      if (contribution.kind === 'change' && life.shown) {
        try { Promise.resolve(contribution.spec.run(this.view(contribution.module, instance), detail)).catch(error => this.report(error, contribution.module)); }
        catch (error) { this.report(error, contribution.module); }
      }
    }
  }
  redraw(contribution) {
    for (const instance of this.area(contribution.area).instances) instance.mounts.get(contribution)?.redraw?.();
  }

  subject(module, instance) {
    const view = this.view(module, instance);
    return instance.subject ? instance.subject(view) : {};
  }
  /** The object a module receives for an instance, always the same one. */
  view(module, instance) {
    let view = instance.views.get(module);
    if (view) return view;
    view = this.commands(module, instance.area, instance);
    const described = instance.describe?.(module) ?? {};
    Object.defineProperties(view, Object.getOwnPropertyDescriptors(described));
    if (instance.element && !('root' in view)) view.root = instance.element;
    instance.views.set(module, Object.freeze(view));
    return view;
  }

  /** The general commands of an area, or of one instance of it. */
  commands(module, area, only) {
    const where = name => `${only ? area : `api.${area}`}.${name}`;
    const quota = only ? only.quotas.get(module) ?? new Quota() : module.quota;
    if (only) only.quotas.set(module, quota);
    const add = (kind, spec) => Object.assign(this.add(module, area, kind, spec, only), { area });
    const handle = contribution => {
      const self = Object.freeze({ remove: contribution.remove,
        ...(contribution.look ? { style: styler(contribution.look, () => self) } : {}) });
      return self;
    };
    const drawn = (name, kind, first, second) => {
      const spec = readButton(where(name), first, second);
      module.checkIcon(spec.icon);
      quota.take(where(name));
      const contribution = add(kind, spec), stop = only ? undefined : this.shortcut(module, area, contribution);
      let active = true;
      const self = Object.freeze({
        style: styler(contribution.look, () => self),
        update: changes => {
          module.life.check();
          if (!active) return;
          const next = readButton(where(name), { ...spec, ...changes });
          module.checkIcon(next.icon);
          Object.assign(spec, next);
          this.redraw(contribution);
        },
        remove: () => { if (!active) return; active = false; quota.free(); stop?.(); contribution.remove(); },
      });
      return self;
    };
    const watch = (kind, name, handler, options = {}) => {
      const spec = { run: readHandler(where(name), handler), types: readTypes(where(name), options.types) };
      return handle(add(kind, spec));
    };
    const all = {
      onOpen: (handler, options) => watch('open', 'onOpen', handler, options),
      onClose: (handler, options) => watch('close', 'onClose', handler, options),
      onChange: (handler, options) => watch('change', 'onChange', handler, options),
      addButton: (first, second) => drawn('addButton', 'button', first, second),
      addMenu: (first, second) => drawn('addMenu', 'menu', first, second),
      addSection: (render, options) => handle(add('section', readSection(where('addSection'), render, options))),
      addTab: (title, render, options = {}) => {
        if (typeof title !== 'string' || !title.trim()) throw new ModuleError('invalid_data', `${where('addTab')} needs a title.`);
        return handle(add('tab', { title, render: readHandler(where('addTab'), render), types: readTypes(where('addTab'), options.types) }));
      },
      replace: (first, second) => {
        const [types, render] = typeof first === 'function' ? [undefined, first] : [first, second];
        return handle(add('replace', { render: readHandler(where('replace'), render), types: readTypes(where('replace'), types) }));
      },
    };
    const names = only ? instanceCommands(area) : areaCommands(area);
    return Object.fromEntries(Object.entries(all).filter(([name]) => names.has(name)));
  }

  /** Entries of an area's context menu for what was clicked, in the order modules added them. */
  menu(area, subjectOf) {
    if (this.role === 'streamer') return [];
    const entries = [];
    for (const contribution of this.area(area).contributions) {
      const { kind, module, spec } = contribution;
      if (kind !== 'menu' || !reaches(spec.for, this.role)) continue;
      const subject = subjectOf(module);
      try { if (spec.when && !spec.when(subject)) continue; } catch (error) { this.report(error, module); continue; }
      entries.push({ label: spec.label, disabled: !!spec.disabled, danger: !!spec.danger, dress: contribution.look.paint,
        glyph: module.icon(spec.icon) ?? make(document, 'span', { class: 'gw-area__no-icon', 'aria-hidden': 'true' }),
        run: () => module.act(() => spec.run(subject)) });
    }
    return entries;
  }
  /** What a menu entry acts on when it is called by its shortcut, set by the table. */
  selected = new Map();
  shortcut(module, area, contribution) {
    const { spec, kind } = contribution;
    if (!spec.key || !this.shared.shortcut || !reaches(spec.for, this.role)) return undefined;
    const target = () => {
      if (kind === 'menu') {
        const subject = this.selected.get(area)?.(module);
        return subject && (!spec.when || spec.when(subject)) ? { subject } : undefined;
      }
      // The window in use, then the one opened last.
      const open = [...this.area(area).instances].filter(instance => instance.mounts.get(contribution)?.shown && this.wanted(contribution, instance));
      const instance = open.find(row => row.element?.contains(row.element.ownerDocument.activeElement)) ?? open.at(-1);
      return instance && { subject: this.subject(module, instance) };
    };
    const stop = this.shared.shortcut({ id: `module:${module.id}:${slug(spec.label)}`, group: module.name, label: spec.label, key: spec.key,
      available: () => !spec.disabled && !!target(),
      run: () => { const found = target(); if (found) void module.act(() => spec.run(found.subject)); } });
    const unlink = module.life.link(stop);
    return () => { unlink(); stop(); };
  }
}

const { areas: AREAS, instances: INSTANCES } = FRONTEND_CONTRACT.modules;
const SCOPED = ['onClose', 'onChange', 'addButton', 'addSection', 'replace'];
export const areaCommands = area => new Set(AREAS[area] ?? []);
/** What an open sheet or a chat message takes for itself. */
const instanceCommands = area => area === 'message' ? new Set(['addButton', 'addSection'])
  : new Set([...SCOPED.filter(name => AREAS[area]?.includes(name)), ...(INSTANCES[area]?.includes('addTab') ? ['addTab'] : [])]);

const slug = text => text.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'command';

export function paintButton(button, spec, module) {
  const doc = button.ownerDocument, icon = module.icon(spec.icon, doc);
  button.replaceChildren(...(icon ? [icon] : []), make(doc, 'span', {}, spec.label));
  if (spec.badge !== undefined && spec.badge !== null) button.append(make(doc, 'b', { class: 'gw-area__badge' }, String(spec.badge)));
  button.disabled = !!spec.disabled;
  button.classList.toggle('gw-area__button--danger', !!spec.danger);
  if (spec.active === undefined) button.removeAttribute('aria-pressed');
  else button.setAttribute('aria-pressed', String(!!spec.active));
}

/** The nodes modules get inside one element, around or in place of the VTT's content. */
export class Layout {
  constructor(instance) { this.instance = instance; }
  parts = new Map();
  tabs = [];
  selected = null;
  get doc() { return this.instance.element.ownerDocument; }
  part(name) {
    let part = this.parts.get(name);
    if (!part) this.parts.set(name, part = make(this.doc, 'div', { class: `gw-area gw-area--${name}` }));
    if (!part.isConnected || !this.instance.element.contains(part)) this.place(name, part);
    part.hidden = false;
    return part;
  }
  place(name, part) {
    const { element, bar, end } = this.instance;
    if ((name === 'bar' || name === 'tabs') && bar) { bar(part); return; }
    if (['tabs', 'bar', 'top'].includes(name) && !(end && name === 'bar')) {
      const order = ['tabs', 'bar', 'top'], before = order.slice(0, order.indexOf(name)).reverse()
        .map(other => this.parts.get(other)).find(other => other?.parentElement === element);
      const anchor = before ?? element.querySelector(':scope > header');
      if (anchor) anchor.after(part); else element.prepend(part);
      return;
    }
    const last = name === 'body' ? this.parts.get('bottom') : null;
    element.insertBefore(part, last?.parentElement === element ? last : null);
  }
  /** The VTT redrew the element and dropped what was in it. */
  repair() {
    for (const [name, part] of this.parts) if (part.childNodes.length && !this.instance.element.contains(part)) this.place(name, part);
    if (this.covered) this.instance.element.setAttribute('data-gw-covered', '');
  }
  fit(name) {
    const part = this.parts.get(name);
    if (!part) return;
    if (!part.childNodes.length) { part.remove(); this.parts.delete(name); }
    else part.hidden = [...part.children].every(child => child.hidden);
  }
  replacement = null;
  replace(owner) {
    this.replacement = make(this.doc, 'div', { class: 'gw-area__replacement', 'data-module': owner });
    this.part('body').append(this.replacement);
    this.arrange();
    return this.replacement;
  }
  restore(root) {
    root.remove();
    if (this.replacement === root) this.replacement = null;
    this.arrange();
  }
  addTab(title, owner) {
    const id = 'gw-tab-' + crypto.randomUUID();
    const root = make(this.doc, 'div', { class: 'gw-area__tab', id, role: 'tabpanel', 'data-module': owner, tabindex: '0' });
    const tab = make(this.doc, 'button', { type: 'button', role: 'tab', 'aria-controls': id }, title);
    root.setAttribute('aria-label', title);
    this.tabs.push({ root, tab });
    this.part('body').append(root);
    this.drawTabs();
    return root;
  }
  removeTab(root) {
    this.tabs = this.tabs.filter(row => row.root !== root);
    root.remove();
    if (this.selected === root) this.selected = null;
    this.drawTabs();
  }
  drawTabs() {
    if (!this.tabs.length) {
      this.parts.get('tabs')?.remove(); this.parts.delete('tabs'); this.first = null;
      this.arrange();
      return;
    }
    const strip = this.part('tabs');
    strip.setAttribute('role', 'tablist');
    this.first ??= make(this.doc, 'button', { type: 'button', role: 'tab' }, this.instance.title?.() ?? '');
    strip.replaceChildren(this.first, ...this.tabs.map(row => row.tab));
    const choose = root => { this.selected = root; this.arrange(); };
    this.first.onclick = () => choose(null);
    for (const { root, tab } of this.tabs) tab.onclick = () => choose(root);
    strip.onkeydown = event => {
      const buttons = [...strip.children], index = buttons.indexOf(event.target.closest('[role=tab]'));
      const next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: buttons.length - 1 }[event.key];
      if (index < 0 || next === undefined) return;
      event.preventDefault();
      const target = buttons[(next + buttons.length) % buttons.length];
      target.click(); target.focus();
    };
    this.arrange();
  }
  covered = false;
  arrange() {
    const covered = !!(this.replacement || this.selected);
    for (const { root, tab } of this.tabs) {
      const on = this.selected === root;
      root.hidden = !on; tab.setAttribute('aria-selected', String(on)); tab.tabIndex = on ? 0 : -1;
    }
    if (this.first) { this.first.setAttribute('aria-selected', String(!this.selected)); this.first.tabIndex = this.selected ? -1 : 0; }
    if (this.replacement) this.replacement.hidden = !!this.selected;
    this.fit('body');
    if (this.covered !== covered) {
      this.covered = covered;
      this.instance.element.toggleAttribute('data-gw-covered', covered);
    }
  }
  clear() {
    for (const part of this.parts.values()) part.remove();
    this.parts.clear(); this.tabs = []; this.selected = this.replacement = null;
    this.instance.element.removeAttribute('data-gw-covered');
    this.covered = false;
  }
}
