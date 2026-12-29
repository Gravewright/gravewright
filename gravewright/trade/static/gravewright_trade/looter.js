import { arrange } from './trader.js';
import { createCharacters } from './characters.js';
import { fromAmount, normalized, toAmount, toCount } from './model.js';

/** The player's side of a chest: take items, take money or split it equally. */
export function createLooter({ api, t, node, button, input, authored, labelled, money, typeName, save, report, announce, signal, collator, sheets }) {
  let chest = null;
  const characters = createCharacters({ api, t, node, authored, signal, report, sheets,
    changed: () => { if (chest?.element.isConnected) chest.repaint(); } });
  // With rules for the sheets, a character has to receive what is taken.
  const ready = () => !sheets() || Boolean(characters.actor());

  /** Taking waits for its answer, and a double click takes once. */
  async function take(row, method, payload, done) {
    row._pending = true; row._show();
    try { const result = await save(method, () => payload); if (result) announce(done(result)); }
    catch (error) { report(error); }
    finally { row._pending = false; row._show(); }
  }
  const act = (label, work) => {
    const element = node('button', 'trade-button', label); element.type = 'button';
    element.addEventListener('click', event => { if (event.detail < 2 && !element.disabled) work(); });
    return element;
  };

  function build(id, current, search) {
    const element = node('div', 'trade-trader'), who = node('div', 'trade-who'), list = node('div', 'trade-entries'), rows = new Map();
    const self = { id, element }, select = characters.control(() => self.repaint());
    who.append(select);
    const coins = purse(id, current);
    element.append(who, coins, list);

    function itemRow(entryId) {
      const row = node('article', 'trade-entry'), info = node('div', 'trade-entry__info'); row.dataset.entryId = entryId;
      const entry = () => current()?.entries?.find(value => value.id === entryId);
      const name = authored(button('', () => row._itemId && window.gravewrightItems?.open(row._itemId), { className: 'trade-entry__name' }));
      const type = node('small'), left = node('span', 'trade-entry__quantity');
      const count = input('number', { min: 1, step: 1, value: 1, 'aria-label': t('Quantity'), 'data-field': 'count' });
      const grab = act(t('Take'), () => {
        const item = entry(), quantity = toCount(count.value, item?.quantity);
        if (item && quantity) void take(row, 'take', { id, entryId, quantity, ...characters.payer() }, result => {
          count.value = 1; return t('Took {0} × {1}.', { 0: result.quantity, 1: item.name });
        });
      });
      info.append(name, type); row.append(info, left, count, grab);
      count.addEventListener('input', () => row._show());
      count.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); grab.click(); } });
      row._show = () => {
        const item = entry();
        if (!item) return;
        row._itemId = item.itemId; name.textContent = item.name; name.disabled = !item.itemId; type.textContent = typeName(item.type);
        left.textContent = `×${item.quantity}`; count.hidden = item.quantity === 1;
        grab.disabled = !toCount(count.value, item.quantity) || !ready() || Boolean(row._pending);
      };
      return row;
    }
    self.repaint = () => {
      const stock = current();
      if (!stock) return;
      const entries = stock.entries || [], words = normalized(search.value), order = collator();
      select._show(); who.hidden = !stock.open || !characters.available().length;
      coins.hidden = !stock.open || !stock.money; coins._show();
      search.hidden = !entries.length;
      for (const key of rows.keys()) if (!entries.some(entry => entry.id === key)) { rows.get(key).remove(); rows.delete(key); }
      const wanted = entries.filter(entry => normalized(`${entry.name} ${typeName(entry.type)}`).includes(words)).sort((a, b) => order.compare(a.name, b.name))
        .map(entry => { if (!rows.has(entry.id)) rows.set(entry.id, itemRow(entry.id)); const row = rows.get(entry.id); row._show(); return row; });
      arrange(list, wanted);
      if (!wanted.length && (!stock.money || entries.length)) list.append(node('p', 'trade-empty', t(!stock.open ? 'Closed chest' : entries.length ? 'No results found.' : 'Nothing here.')));
    };
    self.paint = self.repaint;
    chest = self; characters.load();
    return self;
  }

  function purse(id, current) {
    const box = node('div', 'trade-coins'), amount = input('number', { min: 0, step: .01, 'data-field': 'amount' });
    const wanted = () => { const value = toAmount(amount.value); return value && value <= (current()?.money ?? 0) ? value : null; };
    const grab = act(t('Take'), () => {
      const total = wanted();
      if (total) void take(box, 'takeMoney', { id, amount: total, ...characters.payer() }, result => {
        amount._typed = false; return t('Took {0}.', { 0: money(result.total, current() || { currency: '' }) });
      });
    });
    const divide = splitButton({ id, current, take: (payload, done) => take(box, 'split', payload, done), act, t, money });
    amount.addEventListener('input', () => { amount._typed = true; box._show(); });
    amount.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); grab.click(); } });
    box.append(labelled(t('Money'), amount), grab, divide);
    box._show = () => {
      const stock = current();
      if (!stock?.open) return;
      if (!amount._typed) amount.value = fromAmount(stock.money);
      grab.disabled = !wanted() || !ready() || Boolean(box._pending);
      divide._show(Boolean(box._pending));
    };
    return box;
  }
  return { build };
}

/** Divides the money equally; the label says into how many shares of how much. */
export function splitButton({ id, current, take, act, t, money }) {
  const element = act('', () => {
    const stock = current(), split = stock?.split;
    if (split) void take({ id, ...split }, result => t('Split among {0}: {1} each.', { 0: result.count, 1: money(result.each, stock) }));
  });
  element.dataset.action = 'split';
  element._show = pending => {
    const stock = current();
    element.hidden = !stock?.split; element.disabled = pending;
    if (stock?.split) element.textContent = t('Split: {0} × {1}', { 0: stock.split.count, 1: money(stock.split.each, stock) });
  };
  return element;
}
