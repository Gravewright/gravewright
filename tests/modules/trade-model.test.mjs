import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../../gravewright/trade/static/gravewright_trade/model.js', import.meta.url), 'utf8');
const { ACTOR_TYPE, STOCK_TYPE, droppedActor, droppedSource, droppedStock, formatAmount, fromAmount, itemSources, offer, search, toAmount, toCount, toQuantity, traders } =
  await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));

test('amounts are whole hundredths in both directions', () => {
  assert.equal(toAmount('12.5'), 1250);
  assert.equal(toAmount('0.29'), 29);
  assert.equal(toAmount('0'), 0);
  for (const text of ['', ' ', '-1', 'x', 'Infinity', '1e30']) assert.equal(toAmount(text), null, text);
  for (const amount of [0, 1, 29, 1250, 1e14]) assert.equal(toAmount(fromAmount(amount)), amount);
  assert.equal(formatAmount(123450, 'gp', 'en'), '1,234.5 gp');
  assert.equal(formatAmount(100, '', 'pt-BR'), '1');
});

test('a merchant pays its share, rounded down to what the coins can express', () => {
  assert.equal(offer(1500, 1, 50), 750);
  assert.equal(offer(333, 3, 50), 499);
  assert.equal(offer(333, 3, 50, 100), 400);
  assert.equal(offer(1500, 2, 0), 0);
});

test('a trade has at least one item and no more than there are', () => {
  assert.equal(toCount('3'), 3);
  assert.equal(toCount('3', 3), 3);
  for (const [text, available] of [['4', 3], ['0'], ['-1'], ['1.5'], [''], ['1000001'], ['1', 0]]) assert.equal(toCount(text, available), null, text);
});

test('only characters the member controls and the system accepts can trade', () => {
  const actors = [{ id: 'a', canEdit: true, actorType: 'hero' }, { id: 'b', canEdit: true, actorType: 'beast' }, { id: 'c', canEdit: false, actorType: 'hero' }];
  assert.deepEqual(traders(actors, { actorTypes: ['hero'] }).map(row => row.id), ['a']);
  assert.deepEqual(traders(actors, { actorTypes: null }).map(row => row.id), ['a', 'b']);
  assert.deepEqual(traders(actors, null).map(row => row.id), ['a', 'b']);
});

test('an empty quantity is unlimited and an invalid one is refused', () => {
  assert.equal(toQuantity(''), null);
  assert.equal(toQuantity('0'), 0);
  assert.equal(toQuantity('12'), 12);
  for (const text of ['-1', '1.5', '1000001', 'x']) assert.equal(toQuantity(text), undefined, text);
});

test('campaign items and compendium items can be sold, other documents cannot', () => {
  const rows = itemSources({ items: [{ id: 'a', name: 'Poção' }] }, { packs: [{ id: 'p', name: 'Gear', entries: [
    { id: 'r', name: 'Rope', kind: 'item' }, { id: 'n', name: 'Thug', kind: 'actor' }] }] }, 'Items');
  assert.deepEqual(rows.map(row => row.source), [{ itemId: 'a' }, { packId: 'p', id: 'r' }]);
  assert.deepEqual(search(rows, 'pocao').map(row => row.name), ['Poção']);
  assert.deepEqual(search(rows, 'gear rope').map(row => row.name), ['Rope']);
  assert.equal(search(rows, '', 1).length, 1);
});

test('a drop is accepted only from this table and only for items', () => {
  const transfer = data => ({ getData: type => data[type] ? JSON.stringify(data[type]) : '' });
  const item = 'application/x-gravewright-item', entry = 'application/x-gravewright-compendium';
  assert.deepEqual(droppedSource(transfer({ [item]: { id: 'a', tableId: 't' } }), 't'), { itemId: 'a' });
  assert.equal(droppedSource(transfer({ [item]: { id: 'a', tableId: 'other' } }), 't'), null);
  assert.deepEqual(droppedSource(transfer({ [entry]: { campaign: 't', packId: 'p', id: 'r', kind: 'item' } }), 't'), { packId: 'p', id: 'r' });
  assert.equal(droppedSource(transfer({ [entry]: { campaign: 't', packId: 'p', id: 'n', kind: 'actor' } }), 't'), null);
  assert.equal(droppedSource(transfer({}), 't'), null);
});

test('a merchant is placed only by a drag from its own table', () => {
  const transfer = value => ({ getData: type => type === STOCK_TYPE ? value : '' });
  assert.equal(droppedStock(transfer(JSON.stringify({ tableId: 't', id: 'm' })), 't'), 'm');
  for (const value of ['', 'x', 'null', JSON.stringify({ tableId: 'other', id: 'm' }), JSON.stringify({ tableId: 't', id: 5 })]) assert.equal(droppedStock(transfer(value), 't'), null, value);
});

test('a sheet dragged from the actor directory is recognised', () => {
  const transfer = value => ({ getData: type => type === ACTOR_TYPE ? value : '' });
  assert.equal(droppedActor(transfer('{"actorId":"a1"}')), 'a1');
  for (const value of ['', '{', 'null', '{"actorId":3}']) assert.equal(droppedActor(transfer(value)), null, value);
});
