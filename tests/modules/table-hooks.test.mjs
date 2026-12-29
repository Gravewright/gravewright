import test from 'node:test';
import assert from 'node:assert/strict';
import * as hooks from '../../gravewright/modules/static/gravewright_modules/table-hooks.js';
import { placeBeside } from '../../gravewright/modules/static/gravewright_modules/placement.js';
import { merged } from '../../gravewright/modules/static/gravewright_modules/merge.js';
import { suggestedKey, storedShortcut } from '../../gravewright/table/static/gravewright_table/shortcuts-model.js';

test('a chat command runs here and any other text stays a message', async () => {
  const said = [], stop = hooks.provideCommand('shout', { label: 'Shout', run: ({ text }) => { said.push(text); } });
  await hooks.runCommand('/Shout  hello there ');
  await hooks.runCommand('/shout');
  assert.deepEqual(said, ['hello there', '']);
  assert.equal(hooks.runCommand('/other hello'), undefined);
  assert.equal(hooks.runCommand('shout'), undefined);
  assert.deepEqual(hooks.commandChoices(), [['/shout', 'Shout']]);
  stop();
  assert.equal(hooks.runCommand('/shout'), undefined);
});

test('readers that arrive late receive what is on the screen', () => {
  const seen = [], reader = { shown: ({ entry }, live) => seen.push(['shown', entry.id, live]), hidden: ({ entry }) => seen.push(['hidden', entry.id]) };
  hooks.messageShown({ id: 'a' }, {}, true);
  const stop = hooks.readMessages(reader);
  hooks.messageShown({ id: 'b' }, {}, true);
  hooks.messageHidden('a'); hooks.messageHidden('a');
  stop(); hooks.messageHidden('b');
  assert.deepEqual(seen, [['shown', 'a', false], ['shown', 'b', true], ['hidden', 'a']]);
  hooks.liveReceived({ entries: [1] });
  let state; hooks.readLive(value => { state = value; })();
  assert.deepEqual(state, { entries: [1] });
});

test('an attachment turns to the other side only when that one fits', () => {
  const size = { width: 100, height: 40 }, bounds = { width: 400, height: 300 };
  assert.deepEqual(placeBeside('top', { x: 100, y: 100, width: 50, height: 50 }, size, bounds, 8), { side: 'top', x: 75, y: 52 });
  assert.equal(placeBeside('top', { x: 100, y: 10, width: 50, height: 50 }, size, bounds, 8).side, 'bottom');
  assert.equal(placeBeside('right', { x: 320, y: 100, width: 50, height: 50 }, size, bounds, 8).side, 'left');
  assert.equal(placeBeside('top', { x: 0, y: 10, width: 400, height: 280 }, size, bounds, 8).side, 'top');
  assert.equal(placeBeside('center', { x: 0, y: 0, width: 0, height: 0 }, size, bounds, 8).x, -50);
});

test('sheet changes merge objects and replace anything else', () => {
  const data = { hp: { now: 5, max: 9 }, tags: ['a', 'b'], name: 'Hero' }, result = merged(data, { hp: { now: 3 }, tags: ['c'], extra: null });
  assert.deepEqual(result, { hp: { now: 3, max: 9 }, tags: ['c'], name: 'Hero', extra: null });
  assert.deepEqual(data.hp, { now: 5, max: 9 });
});

test('a module suggests a free key and its shortcut can be kept', () => {
  const entries = [{ id: 'tool:game:select', defaultKey: 'V' }];
  assert.equal(suggestedKey(entries, 'Shift+Y', {}), 'Shift+Y');
  assert.equal(suggestedKey(entries, 'V', {}), '');
  assert.equal(suggestedKey(entries, 'V', { 'tool:game:select': 'B' }), 'V');
  assert.equal(suggestedKey(entries, 'F3', {}), '');
  assert.equal(storedShortcut('module:my.module:make-it-speak'), true);
  assert.equal(storedShortcut('module:my.module:../x'), false);
});
