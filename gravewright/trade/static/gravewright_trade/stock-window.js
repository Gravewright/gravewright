import { gravewright } from '/static/gravewright_modules/frontend-api.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { registerEscapeClose } from '/static/gravewright_web/escape.js';
import { restoreWindow } from '/static/gravewright_table/window-controls.js';
import { confirmRemoval, openFormModal } from '/static/gravewright_table/form-modal.js';
import { pickImage } from './image-picker.js';
import { arrange, column, createTrader } from './trader.js';
import { createLooter, splitButton } from './looter.js';
import { ACTOR_TYPE, DROP_TYPES, STOCK_TYPE, droppedActor, droppedSource, formatAmount, fromAmount, normalized, search, toAmount, toQuantity } from './model.js';

/**
 * The window of one kind of stock: the GM's editor for it and what a player does with it.
 * Merchants and chests share the list, the items, the image and the place on the map. The window
 * of chests also has the drops linked to a sheet and what each dead creature left.
 */
export function stockWindow({ kinds, opener, key: windowKey, glyph: symbol, text }) {
  const root = document.querySelector('#table-workspace'), toggle = root?.querySelector(opener);
  if (!toggle) return undefined;
  const [kind] = kinds, chest = kind === 'chest', placeable = stock => ['merchant', 'chest'].includes(stock.kind);
  const scope = new AbortController(), { signal } = scope, gm = root.dataset.role === 'gm';
  const api = gravewright.forTable(root.dataset.tableId), translator = createTranslator(), t = (key, params) => translator.t(key, params);
  const typeNames = createTranslator(root.dataset.systemId || 'gravewright');
  let stocks = [], types = [], sheets = null, shown = null, panel, parts, unregisterEscape, saving = Promise.resolve();
  let adding = false, sources, sourcesRead, actors = [];

  const node = (tag, className, text) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  };
  const icon = name => document.querySelector('#trade-icons').content.querySelector(`[data-icon="${name}"]`).firstElementChild.cloneNode(true);
  const button = (label, work, { glyph, lead, className = 'trade-button' } = {}) => {
    const element = node('button', className); element.type = 'button';
    if (glyph) { element.append(icon(glyph)); element.title = label; element.setAttribute('aria-label', label); }
    else { element.textContent = label; if (lead) element.prepend(icon(lead)); }
    element.addEventListener('click', () => Promise.resolve().then(work).catch(report));
    return element;
  };
  const authored = element => { element.setAttribute('translate', 'no'); return element; };
  const money = (amount, stock) => formatAmount(amount, stock.currency, translator.locale || 'en');
  const typeName = id => {
    const type = types.find(row => row.id === id);
    return type?.labelKey && typeNames.has(type.labelKey) ? typeNames.t(type.labelKey) : type?.label || id;
  };
  // The loot of a creature whose name is masked has none.
  const title = stock => stock.name || t('Loot');
  const sheetName = stock => actors.find(actor => actor.id === stock.actorId)?.name || '';
  const current = () => stocks.find(stock => stock.id === shown);
  function report(error) {
    if (!panel || error?.name === 'AbortError') return;
    parts.error.textContent = error ? t(error.message) : ''; parts.error.hidden = !error;
    if (error) announce();
  }
  function announce(text) {
    if (!panel) return;
    parts.note.textContent = text || ''; parts.note.hidden = !text;
  }

  function receive(state) {
    if (signal.aborted || !Array.isArray(state?.stocks)) return;
    stocks = state.stocks.filter(stock => kinds.includes(stock.kind)); types = state.types; sheets = state.sheets ?? null;
    toggle.hidden = !gm && !stocks.length;
    if (!panel) return;
    if (!gm && !stocks.length) close(); else render();
  }
  const refresh = async () => receive(await api.trade.state({}, { signal }));
  // One change at a time, each with the revision the previous one left.
  function save(method, build) {
    const task = saving.then(async () => {
      report(); announce();
      const payload = build();
      if (!payload) return;
      try { return await api.trade[method](payload, { signal }); }
      finally { await refresh(); }
    });
    saving = task.catch(() => {});
    return task;
  }
  const change = (id, fields) => save('update', () => {
    const stock = stocks.find(row => row.id === id);
    return stock && { id, version: stock.version, ...fields };
  });
  const changeEntry = (id, entryId, fields, method = 'updateEntry') => save(method, () => {
    const entry = stocks.find(row => row.id === id)?.entries.find(row => row.id === entryId);
    return entry && { id, entryId, version: entry.version, ...fields };
  });
  async function add(id, source, fields = {}) {
    const added = await save('addEntries', () => ({ id, sources: [source], ...fields }));
    if (!added) return;
    // An item without a price of its own would be given away unnoticed.
    const entry = stocks.find(row => row.id === id)?.entries.find(row => row.id === added.entryIds[0]);
    if (!chest && entry && !entry.price && !('price' in fields)) report(Error('This item has no price.'));
  }

  /**
   * A field saves when it is left or on Enter. It keeps what was typed until that change is
   * stored: an older state arriving meanwhile must neither show nor save the previous value.
   */
  function field(element, read, store, show) {
    let pending = 0;
    element._show = () => { if (!element._dirty && !pending && element.ownerDocument.activeElement !== element) element.value = show(); };
    element.addEventListener('input', () => { element._dirty = true; });
    element.addEventListener('change', async () => {
      if (!element._dirty) return;
      const value = read(element.value);
      element._dirty = false;
      if (value === undefined) { element.value = show(); return; }
      pending += 1;
      try { await store(value); } catch (error) { report(error); }
      finally { pending -= 1; element._show(); }
    });
    element.addEventListener('keydown', event => {
      if (event.key === 'Enter' && element.localName !== 'textarea') { event.preventDefault(); element.blur(); }
    });
    return element;
  }
  function input(type, attributes = {}) {
    const element = node('input'); element.type = type;
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    return element;
  }
  const labelled = (text, control) => { const label = node('label', 'trade-field'); label.append(node('span', '', text), control); return label; };
  const amount = text => toAmount(text) ?? undefined;

  const face = stock => stock.image || (chest && !stock.open && stock.kind !== 'drops' ? 'chest-closed' : symbol);
  function portrait(stock, className) {
    const frame = node('span', className);
    if (stock.image) { const picture = node('img'); picture.src = stock.image; picture.alt = ''; frame.append(picture); }
    else frame.append(icon(face(stock)));
    return frame;
  }
  /** The GM drags a stock from the window to the map. */
  function draggable(element, id) {
    if (!gm) return;
    element.draggable = true;
    element.addEventListener('dragstart', event => {
      event.dataTransfer.setData(STOCK_TYPE, JSON.stringify({ tableId: root.dataset.tableId, id })); event.dataTransfer.effectAllowed = 'copy';
    });
  }
  const select = id => { shown = id; report(); render(); };
  function renderList() {
    const list = node('div', 'trade-merchants');
    for (const stock of stocks) {
      const card = node('button', 'trade-merchant'); card.type = 'button'; card.dataset.merchantId = stock.id; if (placeable(stock)) draggable(card, stock.id);
      card.append(portrait(stock, 'trade-merchant__image'), authored(node('strong', '', title(stock))));
      if (stock.kind === 'drops') { card.append(authored(node('small', '', sheetName(stock)))); card.addEventListener('click', () => select(stock.id)); list.append(card); continue; }
      if (gm || chest) card.append(node('small', stock.open ? 'is-open' : '', t(chest && !gm ? (stock.open ? 'Open chest' : 'Closed chest') : stock.open ? 'Open to players' : 'Closed to players')));
      card.addEventListener('click', () => select(stock.id));
      list.append(card);
    }
    if (!stocks.length) list.append(node('p', 'trade-empty', t(text.none)));
    parts.view.replaceChildren(...(gm ? [toolbar(), list] : [list])); parts.shop = undefined;
  }
  function toolbar() {
    const bar = node('div', 'trade-toolbar');
    bar.append(button(t(text.create), () => openFormModal(t(text.create), [{ name: 'name', label: t('Name'), required: true }],
      async form => { const result = await save('create', () => ({ kind, name: form.elements.name.value })); shown = result.id; render(); },
      { key: `trade:create:${kind}` }), { lead: 'add' }));
    return bar;
  }

  const visitor = gm && chest ? null : (chest ? createLooter : createTrader)({ gm, api, t, node, button, icon, input, authored, labelled, money, typeName, save, report, announce, signal,
    collator: () => new Intl.Collator(translator.locale || 'en', { sensitivity: 'base', numeric: true }), sheets: () => sheets });

  /** The view is built once per stock; updates change values and rows in place. */
  function buildShop(stock) {
    const id = stock.id, now = () => stocks.find(row => row.id === id) || stock;
    const shop = { id, kind: stock.kind, rows: new Map(), fields: [] }, top = node('header', 'trade-shop');
    const keep = control => { shop.fields.push(control); return control; };
    const about = node('div', 'trade-shop__about');
    shop.portrait = gm ? button(t('Change image'), () => pickImage(api, now().assetId, assetId => change(id, { assetId })), { className: 'trade-shop__portrait' })
      : node('span', 'trade-shop__portrait');
    if (gm) { shop.portrait.setAttribute('aria-label', t('Change image')); if (placeable(stock)) draggable(shop.portrait, id); }
    if (gm) {
      const name = keep(field(authored(input('text', { maxlength: 120, 'aria-label': t('Name') })), value => value.trim() || undefined,
        value => change(id, { name: value }), () => now().name));
      name.classList.add('trade-shop__name');
      const description = node('textarea', 'trade-shop__description'); description.maxLength = 4000; description.rows = 2;
      description.placeholder = t('Description'); description.setAttribute('aria-label', t('Description'));
      about.append(name, keep(field(authored(description), value => value.trim(), value => change(id, { description: value }), () => now().description)));
      const settings = node('div', 'trade-shop__settings');
      const check = (name, label) => {
        const control = input('checkbox'), line = labelled(t(label), control); line.classList.add('trade-field--check');
        control._show = () => { control.checked = now()[name]; }; keep(control);
        control.addEventListener('change', () => change(id, { [name]: control.checked }).catch(error => { control._show(); report(error); }));
        return line;
      };
      settings.append(
        labelled(t('Money'), keep(field(input('number', { min: 0, step: .01, 'data-field': 'money' }), amount, value => change(id, { money: value }), () => fromAmount(now().money)))),
        labelled(t('Currency'), keep(field(authored(input('text', { maxlength: 12, 'data-field': 'currency' })), value => value.trim(), value => change(id, { currency: value }), () => now().currency))),
        ...(chest ? [stock.kind === 'drops' ? node('span') : splitter(id, now, keep), check('shown', 'Visible while closed')] : [labelled(t('Buys at (%)'), keep(field(input('number', { min: 0, max: 200, step: 1, 'data-field': 'rate' }), value => /^\d{1,3}$/.test(value) && Number(value) <= 200 ? Number(value) : undefined, value => change(id, { rate: value }), () => String(now().rate))))]),
        check('open', 'Open to players'));
      settings.classList.toggle('trade-shop__settings--chest', chest);
      if (chest && stock.kind !== 'loot') settings.append(labelled(t('Sheet'), sheetSelect(id, now, keep)));
      top.append(shop.portrait, about, settings);
    } else {
      shop.name = authored(node('h2', 'trade-shop__name')); shop.description = authored(node('p', 'trade-shop__description'));
      shop.money = node('p', 'trade-shop__money'); about.append(shop.name, shop.description, shop.money); top.append(shop.portrait, about);
    }
    const bar = node('div', 'trade-toolbar');
    bar.append(button(t(text.title), () => { shown = null; adding = false; report(); render(); }, { glyph: 'back', className: 'trade-icon' }));
    shop.query = input('search', { placeholder: t('Search items'), 'aria-label': t('Search items') }); shop.query.oninput = () => { if (gm) paintShop(false); else shop.visitor.repaint(); };
    bar.append(shop.query);
    if (gm) {
      adding ||= !stock.entries.length;
      shop.add = button(t('Add items'), () => { adding = !adding; paintShop(); if (adding) shop.picker.querySelector('input').focus(); }, { lead: 'add' });
      if (chest) bar.append(shop.add);
      if (placeable(stock)) bar.append(button(t('Place on map'), () => {
        const request = { id, placed: false };
        window.dispatchEvent(new CustomEvent('gravewright:place-stock', { detail: request }));
        if (!request.placed) throw Error('No map is open.');
        report();
      }, { glyph: 'place', className: 'trade-icon' }));
      bar.append(button(t(text.remove), () => {
        confirmRemoval({ title: t(text.remove), name: title(now()), owner: bar, action: async () => {
          await save('delete', () => ({ id, version: now().version })); shown = null; render();
        } });
      }, { glyph: 'delete', className: 'trade-icon' }));
      shop.picker = buildPicker(id);
    }
    const sale = gm && !chest ? column(node, 'buy', t('Sale'), shop.add) : null;
    shop.list = sale?.list || node('div', 'trade-entries');
    if (gm) {
      shop.columns = node('div', 'trade-columns');
      shop.columns.classList.toggle('trade-columns--chest', chest);
      shop.columns.append(...['Item', ...(chest ? [] : ['Price']), 'Quantity'].map(label => node('span', '', t(label))));
    }
    if (visitor) shop.visitor = visitor.build(id, () => stocks.find(row => row.id === id), shop.query);
    if (sale) {
      const sides = node('div', 'trade-sides');
      shop.list.before(shop.picker, shop.columns); sides.append(sale.element, shop.visitor.element);
      parts.view.replaceChildren(bar, top, sides); parts.shop = shop;
      return;
    }
    parts.view.replaceChildren(bar, top, ...(gm ? [shop.picker, shop.columns, shop.list] : [shop.visitor.element]));
    parts.shop = shop;
  }
  /** Linking a sheet makes these its drops: every token of it that dies leaves a copy. */
  function sheetSelect(id, now, keep) {
    const select = authored(node('select'));
    select.addEventListener('change', () => link(id, select.value || null).catch(error => { select._show(true); report(error); }));
    select._show = force => {
      const order = new Intl.Collator(translator.locale || 'en', { sensitivity: 'base', numeric: true });
      const rows = [...actors].sort((a, b) => order.compare(a.name, b.name)), key = rows.map(row => `${row.id}:${row.name}`).join('\n');
      if (select._key !== key) {
        select._key = key;
        const none = node('option', '', t('No sheet')); none.value = '';
        select.replaceChildren(none, ...rows.map(row => { const option = node('option', '', row.name); option.value = row.id; return option; }));
      }
      if (force || select.ownerDocument.activeElement !== select || select.value !== (now().actorId || '')) select.value = now().actorId || '';
    };
    return keep(select);
  }
  const link = (id, actorId) => change(id, { actorId });
  /** The GM can hand the money out too. */
  function splitter(id, now, keep) {
    const element = splitButton({ id, current: now, t, money,
      take: async (payload, done) => { element._show(true); try { const result = await save('split', () => payload); if (result) announce(done(result)); } catch (error) { report(error); } finally { element._show(false); } },
      act: (label, work) => { const control = node('button', 'trade-button', label); control.type = 'button'; control.addEventListener('click', event => { if (event.detail < 2) work(); }); return control; } });
    const show = element._show, cell = node('div', 'trade-split'); cell.append(element);
    keep({ _show: () => show(false) });
    return cell;
  }
  function buildPicker(id) {
    const picker = node('section', 'trade-picker'), query = input('search', { placeholder: t('Search items and compendiums'), 'aria-label': t('Search items and compendiums') });
    const results = node('div', 'trade-picker__results');
    picker.setAttribute('aria-label', t('Add items')); picker.hidden = true; picker.append(query, results, buildWritten(id));
    picker._paint = () => {
      // A system without items or compendiums has nothing to search.
      query.hidden = results.hidden = Boolean(sources && !sources.length);
      const found = search(sources || [], query.value);
      results.replaceChildren(...found.map(row => {
        const line = node('div', 'trade-picker__row'), text = node('span');
        text.append(authored(node('strong', '', row.name)), authored(node('small', '', row.from)));
        const worth = node('span', 'trade-entry__price', chest || row.price === null ? '' : money(row.price, current()));
        line.append(text, worth, button(t('Add {0}', { 0: row.name }), () => add(id, row.source), { glyph: 'add', className: 'trade-icon' }));
        return line;
      }));
      if (!found.length) results.append(node('p', 'trade-empty', t(sources ? 'No results found.' : 'Loading…')));
    };
    query.oninput = picker._paint;
    return picker;
  }
  /** An item written here: its name, its type when the system has them, and its price. */
  function buildWritten(id) {
    const form = node('form', 'trade-written'), kinds = types.filter(type => type.sold);
    const name = authored(input('text', { maxlength: 120, required: '', 'data-field': 'name' }));
    const type = kinds.length ? node('select') : null, price = chest ? null : input('number', { min: 0, step: .01, required: '', 'data-field': 'price' });
    for (const row of kinds) { const option = node('option', '', typeName(row.id)); option.value = row.id; type.append(option); }
    // Plain equipment is the safest guess, whatever comes first in the system.
    const plain = kinds.find(row => /equip|gear|item|object/i.test(`${row.id} ${row.label}`));
    for (const option of type?.options || []) option.defaultSelected = option.value === plain?.id;
    const submit = node('button', 'trade-button', t('Add')); submit.type = 'submit'; submit.prepend(icon('add'));
    form.setAttribute('aria-label', t('Create item'));
    form.append(labelled(t('Item name'), name), ...(type ? [labelled(t('Type'), type)] : []), ...(price ? [labelled(t('Price'), price)] : []), submit);
    form.classList.toggle('trade-written--typed', Boolean(type)); form.classList.toggle('trade-written--priced', Boolean(price));
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const value = price ? toAmount(price.value) : 0;
      if (!name.value.trim() || value === null || submit.disabled) return;
      submit.disabled = true;
      try {
        await add(id, { name: name.value.trim(), ...(type ? { type: type.value } : {}) }, price ? { price: value } : {});
        form.reset(); name.focus();
      } catch (error) { report(error); } finally { submit.disabled = false; }
    });
    return form;
  }
  async function readSources() {
    if (sourcesRead) return sourcesRead;
    sourcesRead = api.trade.goods({ id: shown }, { signal }).then(({ items }) => {
      const order = new Intl.Collator(translator.locale || 'en', { sensitivity: 'base', numeric: true });
      sources = items.map(row => ({ ...row, from: row.from || t('Items') })).sort((a, b) => order.compare(a.name, b.name));
      parts?.shop?.picker?._paint();
    }).catch(report).finally(() => { sourcesRead = undefined; });
    return sourcesRead;
  }
  function buildRow(shop, entryId) {
    const now = () => stocks.find(row => row.id === shop.id)?.entries.find(row => row.id === entryId);
    const row = node('article', 'trade-entry'), info = node('div', 'trade-entry__info'); row.dataset.entryId = entryId;
    const name = authored(button('', () => { const itemId = now()?.itemId; if (itemId) return window.gravewrightItems?.open(itemId); }, { className: 'trade-entry__name' }));
    const type = node('small'); info.append(name, type); row.append(info);
    const controls = [];
    const price = chest ? null : field(input('number', { min: 0, step: .01, 'aria-label': t('Price'), title: t('Price'), 'data-field': 'price' }), amount,
      value => changeEntry(shop.id, entryId, { price: value }), () => fromAmount(now()?.price ?? 0));
    const quantity = field(input('number', { min: chest ? 1 : 0, step: 1, ...(chest ? {} : { placeholder: '∞' }), 'aria-label': t('Quantity'), title: t('Quantity'), 'data-field': 'quantity' }), value => { const count = toQuantity(value); return chest && !count ? undefined : count; },
      value => changeEntry(shop.id, entryId, { quantity: value }), () => now()?.quantity ?? '');
    const hide = button(t('Hide from players'), () => changeEntry(shop.id, entryId, { hidden: !now().hidden }), { glyph: 'shown', className: 'trade-icon' });
    const fields = price ? [price, quantity] : [quantity];
    controls.push(...fields); row.append(...fields, hide,
      button(t('Remove'), () => void confirmRemoval({ title: t('Remove entry'), name: now().name, submitLabel: 'Remove', owner: row,
        action: () => changeEntry(shop.id, entryId, {}, 'removeEntry') }), { glyph: 'delete', className: 'trade-icon' }));
    row._hide = hide;
    row._paint = entry => {
      name.textContent = entry.name; name.disabled = !entry.itemId; type.textContent = typeName(entry.type);
      for (const control of controls) control._show();
      row.classList.toggle('is-hidden', entry.hidden);
      if (row._hide._hidden !== entry.hidden) {
        row._hide._hidden = entry.hidden; row._hide.replaceChildren(icon(entry.hidden ? 'hidden' : 'shown'));
        const label = t(entry.hidden ? 'Show to players' : 'Hide from players'); row._hide.title = label; row._hide.setAttribute('aria-label', label);
      }
    };
    return row;
  }
  function paintShop(fresh = true) {
    const stock = current(), shop = parts.shop;
    if (shop._face !== face(stock)) { shop._face = face(stock); shop.portrait.replaceChildren(...portrait(stock).childNodes); }
    for (const control of shop.fields) control._show();
    if (!gm) {
      shop.name.textContent = title(stock); shop.description.textContent = stock.description || ''; shop.description.hidden = !stock.description;
      // A chest that is still closed says nothing about its contents.
      shop.money.hidden = chest && !stock.money;
      if (!shop.money.hidden) shop.money.replaceChildren(icon('money'), document.createTextNode(money(stock.money, stock)));
      shop.visitor.paint();
      return;
    }
    shop.columns.hidden = !stock.entries.length;
    shop.add.setAttribute('aria-pressed', String(adding)); shop.picker.hidden = !adding;
    if (adding && !shop._reading) { shop._reading = true; shop.picker._paint(); void readSources(); }
    if (!adding) shop._reading = false;
    const query = normalized(shop.query.value), order = new Intl.Collator(translator.locale || 'en', { sensitivity: 'base', numeric: true });
    const visible = stock.entries.filter(entry => normalized(`${entry.name} ${typeName(entry.type)}`).includes(query))
      .sort((a, b) => order.compare(a.name, b.name));
    for (const id of shop.rows.keys()) if (!stock.entries.some(entry => entry.id === id)) { shop.rows.get(id).remove(); shop.rows.delete(id); }
    shop.query.hidden = !stock.entries.length;
    const wanted = visible.map(entry => {
      if (!shop.rows.has(entry.id)) shop.rows.set(entry.id, buildRow(shop, entry.id));
      const row = shop.rows.get(entry.id); row._paint(entry); return row;
    });
    arrange(shop.list, wanted);
    if (!wanted.length) shop.list.append(node('p', 'trade-empty', t(query ? 'No results found.' : 'No items.')));
    if (fresh) shop.visitor?.paint(); else shop.visitor?.repaint();
  }
  function render() {
    if (!panel) return;
    if (!gm && stocks.length === 1 && !shown) shown = stocks[0].id;
    const stock = current();
    if (!stock) { shown = null; adding = false; renderList(); return; }
    if (parts.shop?.id !== stock.id || parts.shop.kind !== stock.kind) buildShop(stock);
    paintShop();
  }
  const linkable = () => chest && ['chest', 'drops'].includes(current()?.kind);
  function dropping(event) { return gm && shown && [...event.dataTransfer.types].some(type => DROP_TYPES.includes(type) || type === ACTOR_TYPE && linkable()); }

  function close() {
    if (!panel) return;
    unregisterEscape(); panel.dispatchEvent(new Event('close')); panel.remove(); panel = parts = undefined; adding = false; sources = undefined;
    toggle.setAttribute('aria-expanded', 'false');
  }
  async function open(id) {
    // A stock that has just come into view may not be in the list yet.
    if (id && !stocks.some(row => row.id === id)) await refresh().catch(() => {});
    if (signal.aborted) return;
    if (id) { if (shown !== id) adding = false; shown = id; }
    if (panel) { restoreWindow(panel); panel.focus(); render(); return; }
    panel = node('section', `gw-window trade-window${chest ? '' : ' trade-window--shop'}`); panel.dataset.movable = ''; panel.dataset.windowKey = windowKey; panel.tabIndex = -1;
    panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-labelledby', `${windowKey}-title`);
    const header = node('header', 'gw-window__titlebar'), title = node('strong'), controls = node('div', 'gw-window__controls');
    header.dataset.moveHandle = ''; title.id = `${windowKey}-title`; title.append(icon(symbol), t(text.title));
    const exit = node('button', 'gw-window__control', '×'); exit.type = 'button'; exit.dataset.close = ''; exit.setAttribute('aria-label', t('Close')); exit.onclick = close;
    controls.append(exit); header.append(title, controls);
    const body = node('div', 'gw-window__body trade-window__body'), view = node('div', 'trade-window__view'), error = node('p', 'trade-error'), note = node('p', 'trade-note');
    error.setAttribute('role', 'alert'); error.hidden = true; note.setAttribute('role', 'status'); note.hidden = true;
    body.append(error, note, view); panel.append(header, body);
    parts = { view, error, note };
    panel.addEventListener('dragover', event => { if (dropping(event)) { event.preventDefault(); event.dataTransfer.dropEffect = 'copy'; panel.classList.add('is-dropping'); } });
    panel.addEventListener('dragleave', event => { if (!panel.contains(event.relatedTarget)) panel.classList.remove('is-dropping'); });
    panel.addEventListener('drop', event => {
      if (!dropping(event)) return;
      event.preventDefault(); event.stopPropagation(); panel.classList.remove('is-dropping');
      const source = droppedSource(event.dataTransfer, root.dataset.tableId), actorId = !source && linkable() ? droppedActor(event.dataTransfer) : null;
      if (source) void add(shown, source).catch(report);
      else if (actorId) void link(shown, actorId).catch(report);
    });
    root.append(panel); unregisterEscape = registerEscapeClose(panel, close);
    toggle.setAttribute('aria-expanded', 'true'); render(); readActors(); void refresh().catch(report);
  }

  toggle.hidden = !gm;
  // Sheets are only read when the GM first opens the window that links them.
  let actorsRead = false;
  const receiveActors = state => { if (Array.isArray(state?.actors)) { actorsRead = true; actors = state.actors; if (panel) render(); } };
  const readActors = () => { if (gm && chest && !actorsRead) void api.actors.state({}, { signal }).then(receiveActors).catch(report); };
  if (gm && chest) window.addEventListener('gravewright:actors.state', event => receiveActors(event.detail), { signal });
  toggle.addEventListener('click', () => { if (panel) close(); else void open(); }, { signal });
  window.addEventListener('gravewright:resources', ({ detail }) => {
    if (detail.module === 'trade') receive(detail.unavailable ? { stocks: [], types: [] } : detail.state);
  }, { signal });
  if (!gm) window.addEventListener('gravewright:stock-pins', () => void refresh().catch(report), { signal });
  translator.onChange(() => { if (parts) { parts.shop = undefined; panel.querySelector(`#${windowKey}-title`).lastChild.textContent = t(text.title); render(); } });
  const dispose = () => { scope.abort(); close(); toggle.hidden = true; };
  window.addEventListener('gravewright:access-revoked', dispose, { once: true });
  window.addEventListener('pagehide', dispose, { once: true });
  return { open };
}
