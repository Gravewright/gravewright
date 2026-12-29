import { ModuleError } from './lifetime.js';
import { make } from './elements.js';
import { readButton, readTools, reaches } from './commands.js';
import { styler } from './styles.js';
import { getPath, mergePatch } from '/static/gravewright_web/vendor/datastar-1.0.3.js';

/**
 * Module buttons after Lighting in the GM's top bar. A button with `tools` is a workspace
 * like the VTT's own: choosing it swaps the tools of the bottom bar. A tool with `run`
 * acts at once; one without it stays chosen, and api.toolbar.tool answers its id.
 */
export class Toolbar {
  constructor({ table, role }) {
    this.role = role;
    this.table = table;
    this.bar = table.querySelector('.game-menubar__layers');
    this.dock = table.querySelector('.game-dock__row');
    this.seen = this.tool;
    this.observer = new MutationObserver(() => this.sync());
    this.observer.observe(table, { attributes: true, attributeFilter: ['data-table-layer'] });
    this.click = () => requestAnimationFrame(() => this.sync());
    window.addEventListener('click', this.click);
  }
  entries = new Set();
  readers = new Set();
  get tool() { return `${getPath('_layer') || 'game'}:${getPath('_tool') || 'select'}`; }
  /** The tool in use: a module's own by its id, one of the VTT as "layer:tool". */
  current(module) {
    const [layer, tool] = this.tool.split(':');
    const own = [...this.entries].find(entry => entry.layer === layer);
    if (!own) return this.tool;
    return own.module === module && own.tools.some(row => row.id === tool) ? tool : null;
  }
  select(module, id) {
    if (!this.bar) throw new ModuleError('permission_denied', 'Only the GM has the top bar.');
    for (const entry of this.entries) if (entry.module === module && entry.tools?.some(row => row.id === id && !row.run)) {
      mergePatch({ _layer: entry.layer, _tool: id }); this.sync(); return;
    }
    const [layer, tool] = typeof id === 'string' ? id.split(':') : [];
    const button = layer && tool && this.table.querySelector(`[data-dock-entry="tool:${CSS.escape(layer)}:${CSS.escape(tool)}"]`);
    if (!button || button.getAttribute('aria-disabled') === 'true') throw new ModuleError('not_found', `api.toolbar.select: unknown tool "${id}".`);
    mergePatch({ _layer: layer, _tool: tool }); this.sync();
  }
  onChange(handler, life) { this.readers.add(handler); return life.link(() => this.readers.delete(handler)); }
  sync() {
    for (const entry of this.entries) entry.draw?.();
    if (this.tool === this.seen) return;
    this.seen = this.tool;
    for (const reader of [...this.readers]) reader();
  }

  add(module, first, second, shortcut) {
    const where = 'api.toolbar.addButton';
    let spec = readButton(where, first, second, ['tools']);
    let tools = spec.tools && readTools(where, spec.tools);
    for (const { icon } of [spec, ...tools ?? []]) module.checkIcon(icon);
    module.quota.take(where);
    const layer = `module-${++Toolbar.count}`;
    const entry = { module, layer, tools: tools ?? [], looks: [] }, look = module.styles.look();
    let unlink = () => {}, stopShortcut, removed = false;
    const remove = () => {
      if (removed) return;
      removed = true; module.quota.free(); unlink(); stopShortcut?.();
      this.entries.delete(entry); look.close(); for (const one of entry.looks) one.close(); entry.button?.remove(); entry.group?.remove();
      if (getPath('_layer') === layer) { mergePatch({ _layer: 'game', _tool: 'select' }); this.sync(); }
    };
    unlink = module.life.link(remove);
    if (this.bar && reaches(spec.for, this.role)) {
      entry.button = make(document, 'button', { type: 'button', class: 'game-menubar__layer', 'data-menubar-shortcut': `layer-${layer}`, 'data-module': module.id });
      entry.button.addEventListener('click', () => {
        if (!entry.tools.length) { void module.act(() => spec.run({}), entry.button); return; }
        mergePatch({ _layer: layer, _tool: entry.tools.find(tool => !tool.run)?.id ?? 'module' });
        this.sync();
      });
      look.dress(entry.button);
      this.bar.append(entry.button);
      entry.draw = () => {
        const on = entry.tools.length ? getPath('_layer') === layer : spec.active;
        set(entry.button, 'aria-pressed', on === undefined ? null : String(!!on));
        entry.button.classList.toggle('game-menubar__layer--on', !!on);
        if (entry.group) {
          const show = getPath('_layer') === layer ? '' : 'none';
          if (entry.group.style.display !== show) entry.group.style.display = show;
          for (const [index, tool] of entry.tools.entries()) {
            const button = entry.group.children[index], chosen = tool.run ? tool.active : getPath('_tool') === tool.id && !show;
            set(button, 'aria-pressed', chosen === undefined ? null : String(!!chosen));
            button.classList.toggle('game-dock__item--on', !!chosen);
          }
        }
      };
      entry.build = () => {
        let hidden = false;
        try { hidden = spec.when ? !spec.when({}) : false; } catch { hidden = true; }
        entry.button.hidden = hidden; entry.button.disabled = !!spec.disabled;
        entry.button.title = spec.label; entry.button.setAttribute('aria-label', spec.label);
        entry.button.replaceChildren(module.icon(spec.icon) ?? '', make(document, 'span', {}, spec.label), ...badge(spec.badge));
        const group = entry.tools.length ? this.group(module, entry, spec) : undefined;
        if (entry.group) { if (group) entry.group.replaceWith(group); else entry.group.remove(); }
        else if (group) this.dock.insertBefore(group, this.dock.querySelector('.game-dock__split'));
        entry.group = group;
        entry.draw();
      };
      this.entries.add(entry);
      entry.build();
      if (spec.key) stopShortcut = shortcut?.({ id: `module:${module.id}:toolbar-${entry.tools.length ? 'tools' : 'button'}-${Toolbar.count}`, group: module.name,
        label: spec.label, key: spec.key, available: () => !entry.button.hidden && !spec.disabled, run: () => entry.button.click() });
    }
    const handle = Object.freeze({ remove, style: styler(look, () => handle), update: changes => {
      module.life.check();
      if (removed) return;
      const next = readButton(where, { ...spec, ...changes }, undefined, ['tools']), list = next.tools && readTools(where, next.tools);
      for (const { icon } of [next, ...list ?? []]) module.checkIcon(icon);
      spec = next; entry.tools = list ?? [];
      entry.build?.();
    } });
    return handle;
  }
  static count = 0;
  group(module, entry, spec) {
    const { layer, tools } = entry;
    for (const look of entry.looks.splice(0)) look.close();
    const group = make(document, 'div', { class: 'game-dock__group', role: 'group', 'aria-label': spec.label, 'data-module-tools': layer, 'data-module': module.id });
    for (const tool of tools) {
      const button = make(document, 'button', { type: 'button', class: `game-dock__item${tool.danger ? ' game-dock__item--danger' : ''}`, 'aria-label': tool.label, 'data-module-tool': tool.id });
      button.append(module.icon(tool.icon) ?? make(document, 'span', { 'aria-hidden': 'true' }, tool.label.slice(0, 1)),
        make(document, 'span', { class: 'game-dock__tip' }, tool.label), ...badge(tool.badge));
      button.disabled = !!tool.disabled;
      if (tool.style) {
        const look = module.styles.look();
        entry.looks.push(look); look.set([tool.style].flat()); look.dress(button);
      }
      button.addEventListener('click', () => {
        if (tool.run) void module.act(() => tool.run({}), button);
        else { mergePatch({ _layer: layer, _tool: tool.id }); this.sync(); }
      });
      group.append(button);
    }
    return group;
  }
  close() { this.observer.disconnect(); window.removeEventListener('click', this.click); }
}

const badge = value => value === undefined || value === null ? [] : [make(document, 'b', { class: 'gw-area__badge' }, String(value))];
function set(element, name, value) {
  if (value === null) element.removeAttribute(name);
  else if (element.getAttribute(name) !== value) element.setAttribute(name, value);
}
