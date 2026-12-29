import test from 'node:test';
import assert from 'node:assert/strict';
import { Lifetime } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';
import { createDatabase } from '../../gravewright/modules/static/gravewright_modules/database.js';

const code = expected => error => error.code === expected;
function start() {
  const sent = [], life = new Lifetime();
  return { sent, life, database: createDatabase({ life, send: async body => { sent.push(body); return body.action; } }) };
}

test('each command names its collection and only what was given', async () => {
  const { sent, database } = start(), rows = database.collection('factions');
  assert.equal(database.collection('factions'), rows);
  await rows.insert({ name: 'Guild' }, { owner: 'u' }); await rows.get('1'); await rows.find(); await rows.count({ value: 1 });
  await rows.find({ value: { $gte: 0 } }, { orderBy: [{ field: 'value' }], limit: 5, cursor: undefined });
  await rows.update('1', { value: 2 }, { ifVersion: 3 });
  assert.equal(await rows.remove('1', { ifVersion: 4 }), undefined);
  assert.deepEqual(sent.map(({ collection, ...body }) => (assert.equal(collection, 'factions'), body)), [
    { action: 'insert', data: { name: 'Guild' }, owner: 'u' }, { action: 'get', id: '1' }, { action: 'find' }, { action: 'count', filter: { value: 1 } },
    { action: 'find', filter: { value: { $gte: 0 } }, orderBy: [{ field: 'value' }], limit: 5 },
    { action: 'update', id: '1', patch: { value: 2 }, ifVersion: 3 }, { action: 'remove', id: '1', ifVersion: 4 }]);
});

test('wrong options and a stopped module send nothing', async () => {
  const { sent, life, database } = start(), rows = database.collection('factions');
  await assert.rejects(rows.find({}, { sort: 'name' }), code('invalid_data'));
  await assert.rejects(rows.update('1', {}, 3), code('invalid_data'));
  assert.throws(() => database.collection(), code('invalid_data'));
  life.close();
  await assert.rejects(rows.find(), code('stale_context'));
  assert.throws(() => database.collection('factions'), code('stale_context'));
  assert.deepEqual(sent, []);
});
