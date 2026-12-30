import test from 'node:test';
import assert from 'node:assert/strict';
import { ModuleBridge, encodeJson, normalized } from '../../gravewright/modules/static/gravewright_modules/browser-bridge.js';
import { createDomainApi } from '../../gravewright/modules/static/gravewright_modules/domain-api.js';
import { HttpClient } from '../../gravewright/modules/static/gravewright_modules/http-client.js';
import { Lifetime } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';

function fixture({ scene, reply = () => ({ value: {} }) } = {}) {
  const sent = [], world = { scene, revision: 'r1' };
  const http = { post: async (path, body, options) => { sent.push({ path, body, options }); return reply(path, body); },
    get: async (path, options) => { sent.push({ path, options }); return reply(path); } };
  return { sent, world, bridge: new ModuleBridge('table', () => world.revision, { http, scene: () => world.scene }) };
}

test('questions to a collection go in the address and changes in a body', async () => {
  const { bridge, sent } = fixture(), life = new Lifetime(), send = bridge.database('module.one', life);
  await send({ action: 'find', collection: 'zones', filter: { label: 'a&b' } });
  await send({ action: 'insert', collection: 'zones', data: {} });
  const url = new URL(sent[0].path, 'https://host.test');
  assert.equal(url.pathname, '/api/tables/table/modules/module.one/database');
  assert.deepEqual(JSON.parse(url.searchParams.get('question')),
    { action: 'find', collection: 'zones', filter: { label: 'a&b' }, moduleSetRevision: 'r1' });
  assert.deepEqual([sent[1].path, sent[1].body.action], ['/api/tables/table/modules/module.one/database', 'insert']);
  await assert.rejects(send({ action: 'count', collection: 'zones', filter: { label: 'x'.repeat(7000) } }), { code: 'limit' });
  await life.close();
});

test('every call names its module and the module set of the moment', async () => {
  const { bridge, sent, world } = fixture(), one = new Lifetime(), two = new Lifetime();
  const a = createDomainApi(bridge.domain('module.one', one).call), b = createDomainApi(bridge.domain('module.two', two).call);
  await a.chat.send({ text: 'one' });
  world.revision = 'r2';
  await b.chat.send({ text: 'two' });
  assert.deepEqual(sent.map(({ path, body }) => [path, body.moduleSetRevision, body.payload.text]), [
    ['/api/tables/table/modules/module.one/api', 'r1', 'one'], ['/api/tables/table/modules/module.two/api', 'r2', 'two']]);
  assert.notEqual(sent[0].body.requestId, sent[1].body.requestId);
  await one.close();
  await assert.rejects(a.items.state(), { code: 'stale_context' });
  await b.items.state();
  await two.close();
});

test('visibility and presentation reads use GET while controls retain retry identity', async () => {
  const {bridge,sent} = fixture({scene:'viewed'}), life=new Lifetime();
  await createDomainApi(bridge.domain('module.one',life).call).visibility.query({observerId:'observer',targetId:'target'});
  const send=bridge.presentations('module.one',life);
  await send({action:'clock'}); await send({action:'list'});
  await send({action:'pause',id:'show',expectedRevision:2,requestId:'same-attempt'});
  const questions=sent.slice(0,3).map(row=>JSON.parse(new URL(row.path,'https://host.test').searchParams.get('question')));
  assert.deepEqual(questions[0],{domain:'visibility',method:'query',payload:{observerId:'observer',targetId:'target',sceneId:'viewed',mapId:'viewed'},moduleSetRevision:'r1'});
  assert.deepEqual(questions.slice(1).map(row=>row.action),['clock','list']);
  assert.deepEqual(sent[3].body,{action:'pause',id:'show',expectedRevision:2,requestId:'same-attempt',moduleSetRevision:'r1'});
  await life.close(); await assert.rejects(send({action:'clock'}),{code:'stale_context'});
});

test('calls follow the scene this member views unless they name another', async () => {
  const { bridge, sent, world } = fixture({ scene: 'viewed' }), life = new Lifetime();
  const api = createDomainApi(bridge.domain('module.one', life).call);
  await api.dice.roll('1d20');
  await api.dice.roll('1d20', { mapId: 'explicit' });
  await api.mindmaps.state();
  world.scene = undefined;
  await api.dice.roll('1d20');
  assert.deepEqual(sent.map(({ body: { payload } }) => [payload.sceneId, payload.mapId]), [
    ['viewed', 'viewed'], [undefined, 'explicit'], [undefined, undefined], [undefined, undefined]]);
  await life.close();
});

test('errors keep the code of the server and what it explained', async () => {
  const http = new HttpClient({ send: async () => ({ ok: false, status: 429, text: JSON.stringify({ error: 'limit', message: 'A live list takes at most 200 items.' }) }) });
  const error = await http.get('/x').catch(value => normalized(value));
  assert.deepEqual([error.code, error.message], ['limit', 'A live list takes at most 200 items.']);
  assert.equal(normalized(Object.assign(Error('?'), { code: 'invalid_request' })).code, 'invalid_data');
  assert.equal(normalized(Error('anything else')).code, 'unavailable');
});

test('only JSON leaves the page', async () => {
  const { bridge, sent } = fixture(), life = new Lifetime();
  for (const value of [{ run() {} }, { n: NaN }, { n: 1n }, { s: Symbol('x') }]) {
    assert.throws(() => encodeJson(value), { code: 'invalid_data' });
    await assert.rejects(async () => bridge.live('module.one', life)({ value }), { code: 'invalid_data' });
  }
  assert.deepEqual(sent, []);
  await life.close();
});

test('stored values name their scope and key', async () => {
  const { bridge, sent } = fixture(), life = new Lifetime(), storage = bridge.storage('module.one', life);
  await storage.table.set('options', { loud: true }, { expectedVersion: 2 });
  await storage.user.get('seen');
  assert.deepEqual(sent.map(({ path, body: { moduleSetRevision, ...body } }) => [path, body]), [
    ['/api/tables/table/modules/module.one/storage', { scope: 'table', action: 'set', key: 'options', value: { loud: true }, expectedVersion: 2 }],
    ['/api/tables/table/modules/module.one/storage', { scope: 'user', action: 'get', key: 'seen' }]]);
  await life.close();
  await assert.rejects(async () => storage.user.get('seen'), { code: 'stale_context' });
});

test('package files are addressed inside the package only', async t => {
  const previous = globalThis.location;
  globalThis.location = { origin: 'http://table.test' };
  t.after(() => { globalThis.location = previous; });
  const life = new Lifetime(), assets = fixture().bridge.assets({ baseUrl: '/api/module-packages/m/1.0.0/digest/' }, life);
  assert.equal(assets.url('img/mark.svg'), 'http://table.test/api/module-packages/m/1.0.0/digest/img/mark.svg');
  for (const path of ['../other', '/absolute', 'https://elsewhere.test/a', 'a//b', 'a?x', '', 7]) assert.throws(() => assets.url(path), { code: 'invalid_data' }, String(path));
  await life.close();
});
