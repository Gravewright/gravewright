/** Amounts travel as whole hundredths of one unit of currency, so sums never round. */
export const MAX_AMOUNT = 1e14;

export function toAmount(text) {
  const value = typeof text === 'string' && !text.trim() ? NaN : Number(text);
  const amount = Math.round(value * 100);
  return Number.isFinite(amount) && amount >= 0 && amount <= MAX_AMOUNT ? amount : null;
}

/** The plain number shown in a numeric field: 1250 becomes "12.5". */
export const fromAmount = amount => String(amount / 100);

export function formatAmount(amount, currency = '', locale = 'en') {
  const number = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(amount / 100);
  return currency ? `${number} ${currency}` : number;
}

/** What a merchant pays: its share of the price, rounded down to what the coins can express. */
export function offer(price, quantity, rate, step = 1) {
  const total = Math.floor(price * quantity * rate / 100);
  return total - total % step;
}

/** A quantity to trade, from one up to what there is; `null` available means no limit. */
export function toCount(text, available = null) {
  const value = /^\d{1,7}$/.test(String(text).trim()) ? Number(text) : 0;
  return value >= 1 && value <= Math.min(1_000_000, available ?? 1_000_000) ? value : null;
}

/** Characters this member can trade with; `sheets` is null when the table settles sheets by hand. */
export const traders = (actors, sheets) => (actors || []).filter(actor => actor.canEdit
  && (!sheets?.actorTypes || sheets.actorTypes.includes(actor.actorType)));

/** An empty field means that the stock never runs out; undefined means invalid. */
export function toQuantity(text) {
  const value = String(text ?? '').trim();
  if (!value) return null;
  return /^\d{1,7}$/.test(value) && Number(value) <= 1_000_000 ? Number(value) : undefined;
}

export const normalized = value => String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** Items a GM can put in a stock: the campaign's own first, then compendium entries. */
export function itemSources(items, compendiums, itemsLabel) {
  return [
    ...(items?.items || []).map(item => ({ key: item.id, name: item.name, from: itemsLabel, source: { itemId: item.id } })),
    ...(compendiums?.packs || []).flatMap(pack => pack.entries.filter(entry => entry.kind === 'item')
      .map(entry => ({ key: `${pack.id}:${entry.id}`, name: entry.name, from: pack.name, source: { packId: pack.id, id: entry.id } }))),
  ];
}

export function search(rows, query, limit = 60) {
  const words = normalized(query).split(/\s+/).filter(Boolean), found = [];
  for (const row of rows) {
    const text = normalized(`${row.name} ${row.from ?? ''}`);
    if (words.every(word => text.includes(word))) found.push(row);
    if (found.length === limit) break;
  }
  return found;
}

/** The stock source named by a drag from the item directory or a compendium. */
export function droppedSource(transfer, tableId) {
  const read = type => { try { return JSON.parse(transfer.getData(type)); } catch { return null; } };
  const item = read('application/x-gravewright-item');
  if (item?.id && item.tableId === tableId) return { itemId: item.id };
  const entry = read('application/x-gravewright-compendium');
  if (entry?.kind === 'item' && entry.campaign === tableId) return { packId: entry.packId, id: entry.id };
  return null;
}
export const DROP_TYPES = ['application/x-gravewright-item', 'application/x-gravewright-compendium'];

export const ACTOR_TYPE = 'application/x-gravewright-actor';
/** The sheet named by a drag from the actor directory. */
export function droppedActor(transfer) {
  try {
    const value = JSON.parse(transfer.getData(ACTOR_TYPE));
    return typeof value?.actorId === 'string' ? value.actorId : null;
  } catch { return null; }
}

export const STOCK_TYPE = 'application/x-gravewright-stock';
/** The stock named by a drag from this table's own merchant or chest window. */
export function droppedStock(transfer, tableId) {
  try {
    const value = JSON.parse(transfer.getData(STOCK_TYPE));
    return value?.tableId === tableId && typeof value.id === 'string' ? value.id : null;
  } catch { return null; }
}
