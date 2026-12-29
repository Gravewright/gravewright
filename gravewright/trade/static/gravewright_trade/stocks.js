import { afterContentReady } from '/static/gravewright_table/content-state.js';
import { stockWindow } from './stock-window.js';

const merchants = stockWindow({
  kinds: ['merchant'], opener: '[data-merchants-open]', key: 'merchants', glyph: 'merchant',
  text: { title: 'Merchants', none: 'No merchants.', create: 'New merchant', remove: 'Delete merchant' },
});
const chests = stockWindow({
  kinds: ['chest', 'drops', 'loot'], opener: '[data-chests-open]', key: 'chests', glyph: 'chest',
  text: { title: 'Treasure', none: 'No chests.', create: 'New chest', remove: 'Delete chest' },
});
const windows = { merchant: merchants, chest: chests, loot: chests };

/** Open the window that shows a stock of this kind. */
window.gravewrightStocks = Object.freeze({ open: (kind, id) => windows[kind]?.open(id) });
afterContentReady(() => window.gravewrightRealtime?.subscribeModule('trade', null));
window.addEventListener('gravewright:connected', () => window.gravewrightRealtime?.subscribeModule('trade', null));
