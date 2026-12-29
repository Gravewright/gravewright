import { normalized, offer, toAmount, toCount, traders } from './model.js';

/** Moving a node drops its focus, so rows already in place are left alone. */
export function arrange(list, rows) {
  for (const child of [...list.children]) if (!rows.includes(child)) child.remove();
  rows.forEach((row, index) => { if (list.children[index] !== row) list.insertBefore(row, list.children[index] || null); });
}

/**
 * The player's side of a shop: what to buy, what to sell and which character trades.
 *
 * When the system package says how its sheets keep money and items, the server lists what the
 * character can sell and changes the sheet. Otherwise items are sold by name.
 */
export function createTrader({ api, t, node, button, icon, input, authored, labelled, money, typeName, save, report, announce, signal, collator, sheets }) {
  let actors = [], chosen = null, shop = null, reading = 0;
  const available = () => traders(actors, sheets());
  const actor = () => available().find(row => row.id === chosen) || available()[0];

  /** Read the character's money and items again; an older answer never replaces a newer one. */
  async function read() {
    const target = shop, who = actor(), turn = ++reading;
    if (!target?.element.isConnected) return;
    if (!sheets() || !who) { target.goods = null; target.repaint(); return; }
    try {
      const goods = await api.trade.goods({ id: target.id, actorId: who.id }, { signal });
      if (turn !== reading || shop !== target) return;
      target.goods = goods; target.repaint();
    } catch (error) {
      if (turn !== reading || shop !== target || error?.name === 'AbortError') return;
      target.goods = null; target.repaint();
      if (error?.code !== 'not_found') report(error);  // A shop that just closed is about to leave the window.
    }
  }
  const receive = state => { if (Array.isArray(state?.actors)) { actors = state.actors; if (shop?.element.isConnected) { shop.repaint(); void read(); } } };
  window.addEventListener('gravewright:actors.state', event => receive(event.detail), { signal });

  /** One line of either list. Trading waits for its answer, and a double click trades once. */
  function line(kind, id) {
    const row = node('article', 'trade-entry'), info = node('div', 'trade-entry__info'), count = input('number', { min: 1, step: 1, value: 1, 'aria-label': t('Quantity') });
    const name = authored(button('', () => row._itemId && window.gravewrightItems?.open(row._itemId), { className: 'trade-entry__name' }));
    const detail = node('small'), left = node('span', 'trade-entry__quantity'), total = node('span', 'trade-entry__price');
    const act = node('button', 'trade-button', t(kind === 'buy' ? 'Buy' : 'Sell')); act.type = 'button';
    count.dataset.field = 'count'; row.dataset[kind === 'buy' ? 'entryId' : 'goodsId'] = id;
    info.append(name, detail); row.append(info, left, total, count, act);
    count.addEventListener('input', () => row._show());
    count.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); act.click(); } });
    act.addEventListener('click', event => { if (event.detail < 2 && !act.disabled && !row._pending) void row._trade(); });
    Object.assign(row, { _name: name, _detail: detail, _left: left, _total: total, _count: count, _act: act });
    return row;
  }
  async function trade(row, method, payload, done) {
    row._pending = true; row._show();
    try {
      const result = await save(method, () => payload);
      if (result) { row._count.value = 1; announce(done(result)); }
    } catch (error) { report(error); }
    finally { row._pending = false; row._show(); void read(); }
  }

  function build(id, current, search) {
    const element = node('div', 'trade-trader'), tabs = node('div', 'trade-tabs'), who = node('div', 'trade-who'), list = node('div', 'trade-entries');
    const select = authored(node('select')), purse = node('span', 'trade-who__money'), form = saleForm();
    const self = { id, element, goods: null, mode: 'buy', buying: new Map(), selling: new Map() };
    tabs.setAttribute('role', 'group'); tabs.setAttribute('aria-label', t('Merchants'));
    for (const [mode, label] of [['buy', 'Buy'], ['sell', 'Sell']]) {
      const tab = button(t(label), () => { self.mode = mode; report(); announce(); self.repaint(); }, { className: 'trade-tab' });
      tab.dataset.mode = mode; tabs.append(tab);
    }
    select.setAttribute('aria-label', t('Character'));
    select.addEventListener('change', () => { chosen = select.value; self.goods = null; self.repaint(); void read(); });
    who.append(select, purse); element.append(tabs, who, form, list);

    const ready = () => !sheets() || Boolean(self.goods && actor());
    const payer = () => actor() ? { actorId: actor().id } : {};
    function buyRow(entryId) {
      const row = line('buy', entryId);
      row._trade = () => {
        const stock = current(), entry = stock?.entries.find(value => value.id === entryId), count = toCount(row._count.value, entry?.quantity);
        if (!entry || !count) return undefined;
        return trade(row, 'buy', { id, entryId, quantity: count, price: entry.price, ...payer() },
          result => t('Bought {0} × {1} for {2}.', { 0: result.quantity, 1: entry.name, 2: money(result.total, stock) }));
      };
      row._show = () => {
        const stock = current(), entry = stock?.entries.find(value => value.id === entryId);
        if (!entry) return;
        const out = entry.quantity === 0, count = toCount(row._count.value, entry.quantity), total = entry.price * (count || 1);
        row._itemId = entry.itemId; row._name.textContent = entry.name; row._name.disabled = !entry.itemId; row._detail.textContent = typeName(entry.type);
        row._left.textContent = entry.quantity === null ? '' : out ? t('Sold out') : `×${entry.quantity}`;
        row._total.textContent = money(total, stock);
        const short = Boolean(sheets() && self.goods && total > self.goods.money);
        row._total.classList.toggle('is-short', short); row.classList.toggle('is-out', out);
        row._count.disabled = out; row._act.disabled = out || !count || short || !ready() || Boolean(row._pending);
      };
      return row;
    }
    function sellRow(goodsId) {
      const row = line('sell', goodsId);
      row._name.disabled = true;
      row._trade = () => {
        const stock = current(), item = self.goods?.items.find(value => value.id === goodsId), count = toCount(row._count.value, item?.quantity);
        if (!item || !count) return undefined;
        return trade(row, 'sell', { id, itemId: goodsId, quantity: count, price: item.price, ...payer() },
          result => t('Sold {0} × {1} for {2}.', { 0: result.quantity, 1: item.name, 2: money(result.total, stock) }));
      };
      row._show = () => {
        const stock = current(), item = self.goods?.items.find(value => value.id === goodsId);
        if (!stock || !item) return;
        const count = toCount(row._count.value, item.quantity), priced = item.price !== null;
        const total = priced ? offer(item.price, count || 1, stock.rate, self.goods.step) : 0, short = total > stock.money;
        row._name.textContent = item.name; row._detail.textContent = typeName(item.type) + (item.lot > 1 ? ` · ${t('pack of {0}', { 0: item.lot })}` : '');
        row._left.textContent = `×${item.quantity}`; row._total.textContent = priced ? money(total, stock) : t('No price');
        row._total.classList.toggle('is-short', short); row._total.classList.toggle('is-unpriced', !priced); row._total.title = short ? t('The merchant does not have enough money.') : '';
        row._count.disabled = !priced || !item.quantity;
        row._act.disabled = !priced || !count || short || Boolean(row._pending);
      };
      return row;
    }
    /** Selling by name, for systems whose sheets the server cannot read. */
    function saleForm() {
      const box = node('form', 'trade-sale'), name = authored(input('text', { maxlength: 120, 'data-field': 'name' })), names = node('datalist');
      const price = input('number', { min: 0, step: .01, 'data-field': 'price' }), count = input('number', { min: 1, step: 1, value: 1, 'data-field': 'count' });
      const total = node('span', 'trade-entry__price'), act = node('button', 'trade-button', t('Sell')); act.type = 'submit';
      names.id = `trade-names-${id}`; name.setAttribute('list', names.id);
      const row = { _count: count };
      box.append(labelled(t('Item'), name), labelled(t('Price'), price), labelled(t('Quantity'), count), total, act, names);
      const known = () => current()?.entries.find(entry => normalized(entry.name) === normalized(name.value.trim()));
      row._show = () => {
        const stock = current(), entry = known();
        if (!stock) return;
        if (entry) price.value = entry.price / 100;
        price.readOnly = Boolean(entry);
        const value = toAmount(price.value), amount = toCount(count.value), sum = value === null || !amount ? null : offer(value, amount, stock.rate);
        total.textContent = sum === null ? '' : money(sum, stock); total.classList.toggle('is-short', sum > stock.money);
        total.title = sum > stock.money ? t('The merchant does not have enough money.') : '';
        act.disabled = !name.value.trim() || sum === null || sum > stock.money || Boolean(row._pending);
      };
      name.addEventListener('input', () => { if (price.readOnly && !known()) price.value = ''; row._show(); });
      for (const control of [price, count]) control.addEventListener('input', () => row._show());
      box.addEventListener('submit', async event => {
        event.preventDefault();
        if (act.disabled) return;
        const stock = current(), sold = name.value.trim();
        await trade(row, 'sell', { id, name: sold, quantity: toCount(count.value), price: toAmount(price.value), ...payer() }, result => {
          name.value = price.value = '';
          return t('Sold {0} × {1} for {2}.', { 0: result.quantity, 1: sold, 2: money(result.total, stock) });
        });
      });
      box._show = () => {
        const wanted = (current()?.entries || []).map(entry => entry.name);
        if (names._key !== wanted.join('\n')) { names._key = wanted.join('\n'); names.replaceChildren(...wanted.map(value => { const option = node('option'); option.value = value; return option; })); }
        row._show();
      };
      return box;
    }
    function rows(map, values, make) {
      for (const key of map.keys()) if (!values.some(value => value.id === key)) { map.get(key).remove(); map.delete(key); }
      const words = normalized(search.value), order = collator();
      return values.filter(value => normalized(`${value.name} ${typeName(value.type)}`).includes(words)).sort((a, b) => order.compare(a.name, b.name))
        .map(value => { if (!map.has(value.id)) map.set(value.id, make(value.id)); const row = map.get(value.id); row._show(); return row; });
    }
    self.repaint = () => {
      const stock = current(), people = available();
      if (!stock) return;
      if (!stock.rate) self.mode = 'buy';
      const selling = self.mode === 'sell', byName = selling && !sheets();
      for (const tab of tabs.children) { tab.setAttribute('aria-pressed', String(tab.dataset.mode === self.mode)); tab.hidden = tab.dataset.mode === 'sell' && !stock.rate; }
      const key = people.map(row => `${row.id}:${row.name}`).join('\n');
      if (select._key !== key) { select._key = key; select.replaceChildren(...people.map(row => { const option = node('option', '', row.name); option.value = row.id; return option; })); }
      if (actor()) select.value = actor().id;
      who.hidden = !people.length; purse.hidden = !self.goods;
      if (self.goods) purse.replaceChildren(icon('money'), document.createTextNode(money(self.goods.money, stock)));
      form.hidden = !byName; list.hidden = byName;
      if (byName) { search.hidden = true; form._show(); return; }
      const source = selling ? self.goods?.items || [] : stock.entries;
      const wanted = selling ? rows(self.selling, source, sellRow) : rows(self.buying, source, buyRow);
      arrange(list, wanted);
      if (!wanted.length) {
        const waiting = selling && people.length && !self.goods;
        list.append(node('p', 'trade-empty', t(selling && !people.length ? 'No characters.' : waiting ? 'Loading…' : source.length ? 'No results found.' : 'No items.')));
      }
      search.hidden = !source.length;
    };
    self.paint = () => { self.repaint(); void read(); };
    shop = self;
    if (!actors.length) void api.actors.state({}, { signal }).then(receive).catch(report);
    return self;
  }
  return { build };
}
