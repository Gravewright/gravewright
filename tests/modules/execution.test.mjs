import test from 'node:test';
import assert from 'node:assert/strict';
import { Lifetime } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';
import { createExecution } from '../../gravewright/modules/static/gravewright_modules/execution.js';

test('events drain pages in order and only advance the cursor after the consumer finishes', async () => {
  const life = new Lifetime(), calls = [], delivered = [];
  const api = createExecution({ life, send: async (_surface, _action, query) => {
    calls.push(query.cursor);
    if (!query.cursor) return { baseline: {}, cursor: 'base', events: [], hasMore: true };
    if (query.cursor === 'base') return { cursor: 'next', events: [{ id: 'one' }], hasMore: true };
    return { cursor: 'end', events: [{ id: 'two' }], hasMore: false };
  } });
  const subscription = api.events.subscribe({ types: ['tokens.moved'] }, async page => { delivered.push(...page.events.map(row => row.id)); });
  await subscription.ready;
  assert.deepEqual(calls, [undefined, 'base', 'next']);
  assert.deepEqual(delivered, ['one', 'two']);
  assert.equal(subscription.cursor, 'end');
  await subscription.remove(); await life.close();
});

test('removing an event subscription aborts pending work and delivers no late callback', async () => {
  const life = new Lifetime();
  let finish, signal, calls = 0;
  const api = createExecution({ life, send: (_surface, _action, _query, options) => {
    signal = options.signal;
    return new Promise(resolve => { finish = resolve; });
  } });
  const subscription = api.events.subscribe({}, () => { calls++; });
  await subscription.remove();
  assert.equal(signal.aborted, true);
  finish({ events: [], cursor: 'late', hasMore: false });
  await assert.rejects(subscription.ready, error => error.code === 'cancelled');
  await Promise.resolve();
  assert.equal(calls, 0);
  await life.close();
});

test('batches preserve caller retry IDs and disposal refuses new work', async () => {
  const life = new Lifetime(), sent = [];
  const api = createExecution({ life, send: async (...args) => { sent.push(args); return { id: 'receipt' }; } });
  const batch = { commands: [] }, options = { requestId: 'fixed' };
  await api.operations.commit(batch, options);
  assert.deepEqual(sent, [['operations', 'commit', batch, options]]);
  await life.close();
  assert.throws(() => api.workflows.start({}), error => error.code === 'stale_context');
});

test('registered executors claim and renew before steps, then finish and dispose', async () => {
  const life = new Lifetime(), sent = [], errors = [];
  let complete;
  const finished = new Promise(resolve => { complete = resolve; });
  const api = createExecution({ life, report: error => errors.push(error), send: async (surface, action, payload) => {
    sent.push({ surface, action, payload });
    if (action === 'list') return [{ id: 'flow', approved: true, canCoordinate: true, state: 'pending' }];
    if (action === 'claim') return { generation: 1, input: {}, checkpoint: {}, steps: [] };
    if (action === 'step') return { completed: true, value: 7 };
    if (action === 'finish') { complete(); return {}; }
    return {};
  } });
  const executor = api.workflows.register('action', async context => {
    assert.equal(await context.roll('attack', '1d6'), 7);
    assert.equal(await context.publish('result', {value:{success:true},audience:{owner:true}}), 7);
    return { done: true };
  });
  assert.throws(() => api.workflows.register('action', () => {}), error => error.code === 'conflict');
  await finished;
  await executor.remove(); await life.close();
  assert.deepEqual(sent.map(call => call.action), ['list', 'claim', 'renew', 'step', 'step', 'finish']);
  assert.equal(sent.find(call=>call.payload.kind==='publish').payload.stepId,'result');
  assert.deepEqual(errors, []);
});
