import test from 'node:test';
import assert from 'node:assert/strict';
import { onTableReady, tableReady } from '../../gravewright/modules/static/gravewright_modules/table-hooks.js';

test('who asks before or after the table is ready is told once', async () => {
  const told = [];
  onTableReady(() => told.push('first'));
  onTableReady(() => told.push('given up'))();
  assert.deepEqual(told, []);
  tableReady(); tableReady();
  assert.deepEqual(told, ['first']);
  onTableReady(() => told.push('late'));
  onTableReady(() => told.push('also given up'))();
  assert.deepEqual(told, ['first'], 'Not in the middle of the call that asks');
  await Promise.resolve();
  assert.deepEqual(told, ['first', 'late']);
});
