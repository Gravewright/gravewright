import { ModuleError } from './lifetime.js';
import { tableApi } from './frontend-api.js';
import { merged, plain } from './merge.js';

const SIZE = { width: [280, 1600], height: [200, 1200] };

/**
 * One open sheet: of an actor, a token or an item. What modules read here is the
 * document as this member may see it; saving uses the versions that were read, so a
 * change somebody else made in between is answered with `conflict` and read again.
 */
export class Sheet {
  constructor({ window: element, life, areas, tableId }) {
    Object.assign(this, { element, life, areas });
    const { itemId, actorId, tokenId, presentationTicket } = element.dataset;
    this.kind = itemId ? 'item' : tokenId ? 'token' : 'actor';
    Object.assign(this, { itemId, actorId, tokenId, ticket: presentationTicket });
    this.api = tableApi(tableId, element.dataset.sceneId, life, presentationTicket);
    this.flush = event => { for (const finish of this.finishing) event.detail.waitUntil(Promise.resolve().then(finish)); };
    element.addEventListener('gravewright:sheet-flush', this.flush);
    this.notice = ({ detail }) => {
      const domain = detail.type === 'api.changed' && detail.payload.domain;
      if (this.view && (this.kind === 'item' ? domain === 'items' : ['actors', 'tokens'].includes(domain))) void this.refresh();
    };
    window.addEventListener('gravewright:api-event', this.notice);
    // Changes made while the connection was down announced themselves to nobody here.
    this.connected = () => { if (this.view) void this.refresh(); };
    window.addEventListener('gravewright:connected', this.connected);
  }
  finishing = new Set();
  revision = 0;
  async read() {
    if (this.kind === 'item') return this.api.items.get(this.itemId);
    return this.api.actors.sheet(this.actorId, this.tokenId ? { tokenId: this.tokenId } : {});
  }
  ready = () => this.loading ??= this.read().then(view => { this.view = view; }).catch(error => { this.loading = undefined; throw error; });
  /** Reads again, once more if something changed meanwhile, and tells the modules. */
  async refresh() {
    if (this.refreshing) { this.again = true; return; }
    this.refreshing = true;
    try {
      do {
        this.again = false;
        const view = await this.read();
        if (JSON.stringify(view) === JSON.stringify(this.view)) continue;
        this.accept(view);
      } while (this.again && !this.life.signal.aborted);
    } catch (error) { if (!this.life.signal.aborted && !['not_found', 'permission_denied', 'forbidden'].includes(error.code)) console.error(error); }
    finally { this.refreshing = false; }
  }
  /** The window follows a new name also when a module draws the sheet. */
  rename(before, name) {
    const title = this.element.querySelector?.(':scope > header strong, :scope > form > header strong');
    if (!name || before === name || title?.textContent !== before) return;
    title.textContent = name;
    if (this.element.getAttribute('aria-label') === before) this.element.setAttribute('aria-label', name);
  }
  /** The size this window opens with; the one the person gave it wins. */
  size(options) {
    if (!plain(options) || Object.keys(options).some(name => !(name in SIZE))) throw new ModuleError('invalid_data', 'sheet.size takes width and height.');
    for (const [name, [least, most]] of Object.entries(SIZE)) {
      const value = options[name];
      if (value === undefined || name === 'height' && value === 'content') continue;
      if (!Number.isFinite(value) || value < least || value > most) throw new ModuleError('invalid_data', `sheet.size: "${name}" goes from ${least} to ${most}${name === 'height' ? ', or is "content"' : ''}.`);
    }
    const { style, dataset } = this.element, { width, height } = options;
    dataset.gwSized = height === 'content' ? 'content' : 'fixed';
    // Short names: the styles of the window recognize a height the person chose by its property.
    for (const [name, value] of [['--gw-sheet-w', width], ['--gw-sheet-h', height]]) {
      if (Number.isFinite(value)) style.setProperty(name, `${value}px`); else style.removeProperty(name);
    }
  }
  unsize() { delete this.element.dataset.gwSized; for (const name of ['--gw-sheet-w', '--gw-sheet-h']) this.element.style.removeProperty(name); }
  accept(view) { this.rename(this.view?.name, view.name); this.view = view; this.revision++; if (this.instance) this.areas.changed(this.instance); }

  async save(changes) {
    this.life.check();
    if (!plain(changes)) throw new ModuleError('invalid_data', 'sheet.save takes the changed fields.');
    if (!this.view?.canEdit || this.ticket) throw new ModuleError('permission_denied', 'This sheet is read only.');
    const { view } = this, data = merged(view.data ?? {}, changes);
    try {
      if (this.kind === 'item') await this.api.items.update({ id: view.id, version: view.version, data });
      else await this.api.actors.saveSheet({ actorId: view.id, ...(view.tokenId ? { tokenId: view.tokenId } : {}), name: view.name, version: view.version, sheetVersion: view.sheetVersion, data });
    } catch (error) {
      if (error?.code === 'conflict') { await this.refresh(); throw new ModuleError('conflict', 'Somebody else changed this sheet. It was read again.'); }
      throw error;
    }
    await this.refresh();
  }

  /** What each module receives; every module gets its own copy of the data. */
  describe = module => {
    const sheet = this;
    let copied = -1, data;
    const document = () => { const { data: _, ...rest } = sheet.view ?? {}; return { ...rest, type: rest.actorType ?? rest.type }; };
    const token = () => sheet.tokenId ? { ...structuredClone(window.gravewrightTokenState?.tokens.find(row => row.id === sheet.tokenId) ?? {}), id: sheet.tokenId } : null;
    return {
      kind: this.kind,
      get actor() { return sheet.kind === 'item' ? null : document(); },
      get token() { return token(); },
      get item() { return sheet.kind === 'item' ? document() : null; },
      get data() { if (copied !== sheet.revision) { copied = sheet.revision; data = structuredClone(sheet.view?.data ?? {}); } return data; },
      get canEdit() { return !!sheet.view?.canEdit && !sheet.ticket; },
      save: changes => sheet.save(changes),
      size(options) {
        module.life.check();
        sheet.size(options);
        sheet.sizing ??= module.life.link(() => { sheet.sizing = undefined; sheet.unsize(); });
      },
      beforeClose(finish) {
        module.life.check();
        if (typeof finish !== 'function') throw new ModuleError('invalid_data', 'sheet.beforeClose takes a function.');
        sheet.finishing.add(finish);
        const unlink = module.life.link(() => sheet.finishing.delete(finish));
        return Object.freeze({ remove() { unlink(); sheet.finishing.delete(finish); } });
      },
    };
  };
  subject = view => ({ sheet: view, actor: view.actor, token: view.token, item: view.item });
  close() {
    this.element.removeEventListener('gravewright:sheet-flush', this.flush);
    window.removeEventListener('gravewright:api-event', this.notice);
    window.removeEventListener('gravewright:connected', this.connected);
    void this.life.close();
  }
}
