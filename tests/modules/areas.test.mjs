import test from 'node:test';
import assert from 'node:assert/strict';
import { Areas } from '../../gravewright/modules/static/gravewright_modules/areas.js';
import { Quota, readButton, readSection, readTools, reaches } from '../../gravewright/modules/static/gravewright_modules/commands.js';
import { createStyles } from '../../gravewright/modules/static/gravewright_modules/styles.js';
import { Lifetime } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';

// Instances here have no element: what they draw is checked in tests/e2e/module_api.py.
globalThis.document ??= { createElement: () => ({ setAttribute() {}, append() {}, className: '' }) };
const module = id => {
  const life = new Lifetime();
  return { id, name: id, life, styles: createStyles({ life }), quota: new Quota(), checkIcon() {}, icon: () => null, act: async work => work() };
};
const instance = (area, extra = {}) => ({ area, ...extra });
const drawable = (areas, row) => {
  row.drawn = [];
  areas.attach(row);
  row.layout = { replace: owner => { row.drawn.push(owner); return owner; }, restore: owner => { row.drawn.splice(row.drawn.indexOf(owner), 1); }, clear() {} };
  return row;
};
const settled = () => new Promise(resolve => setTimeout(resolve));

test('a handler hears what is open now and what opens later, once each, until it is removed', async () => {
  const areas = new Areas(), one = module('one'), api = areas.commands(one, 'sheet'), heard = [];
  const first = areas.attach(instance('sheet', { type: 'hero', describe: () => ({ name: 'first' }) }));
  const handle = api.onOpen(sheet => { heard.push(`open ${sheet.name}`); return () => heard.push(`left ${sheet.name}`); });
  api.onClose(sheet => heard.push(`close ${sheet.name}`));
  const second = areas.attach(instance('sheet', { describe: () => ({ name: 'second' }) }));
  areas.detach(first);
  await settled();
  assert.deepEqual(heard, ['open first', 'open second', 'close first', 'left first']);
  handle.remove(); handle.remove();
  areas.attach(instance('sheet', { describe: () => ({ name: 'third' }) }));
  await one.life.close();
  areas.detach(second);
  await settled();
  assert.deepEqual(heard, ['open first', 'open second', 'close first', 'left first', 'left second']);
});

test('types choose documents and one failing module does not reach the others', async () => {
  const reports = [], areas = new Areas({ report: (error, from) => reports.push([from.id, error.message]) }), heard = [];
  areas.commands(module('bad'), 'sheet').onOpen(() => { throw Error('broken'); });
  areas.commands(module('good'), 'sheet').onOpen(() => heard.push('good'), { types: ['hero'] });
  areas.attach(instance('sheet', { type: 'hero' }));
  areas.attach(instance('sheet', { type: 'monster' }));
  await settled();
  assert.deepEqual(heard, ['good']);
  assert.deepEqual(reports, [['bad', 'broken'], ['bad', 'broken']]);
});

test('what an open sheet received ends with it', async () => {
  const areas = new Areas(), one = module('one'), changes = [];
  const row = areas.attach(instance('sheet'));
  areas.commands(one, 'sheet').onOpen(sheet => { sheet.onChange(() => changes.push('changed')); });
  areas.changed(row);
  areas.detach(row);
  areas.changed(row);
  assert.deepEqual(changes, ['changed']);
  assert.equal([...areas.area('sheet').contributions].length, 1);
  assert.throws(() => areas.view(one, row).onChange(() => {}), { code: 'stale_context' });
});

test('the GM chooses who draws an area; without a choice it is the system, or the only candidate', () => {
  let chosen;
  const areas = new Areas({ chosen: () => chosen }), covered = [];
  const row = drawable(areas, instance('sheet', { system: 'system', cover: on => { covered.push(on); } }));
  const replace = id => areas.commands(module(id), 'sheet').replace(() => {});
  areas.start();
  assert.deepEqual(covered, [false]);
  const alone = replace('one');
  assert.deepEqual([row.drawn, covered], [['one'], [false, true]]);
  const two = replace('two');
  assert.deepEqual([row.drawn, covered.at(-1)], [[], false]);
  chosen = 'two'; areas.resettle();
  assert.deepEqual(row.drawn, ['two']);
  chosen = undefined; replace('system');
  assert.deepEqual(row.drawn, ['system']);
  assert.deepEqual(areas.candidates(), { sheet: ['one', 'two', 'system'] });
  alone.remove(); two.remove();
  assert.deepEqual(row.drawn, ['system']);
});

test('a replacement that cannot be drawn gives the content back', async () => {
  const areas = new Areas({ report() {} }), covered = [];
  const row = drawable(areas, instance('sheet', { cover: on => { covered.push(on); } }));
  areas.start();
  areas.commands(module('one'), 'sheet').replace(async () => { throw Error('broken'); });
  await settled();
  assert.deepEqual([row.drawn, covered], [[], [false, true, false]]);
  // The same for one that fails at once, in a sheet that was already read.
  areas.commands(module('two'), 'sheet').replace(() => { throw Error('broken'); });
  await settled();
  assert.equal(covered.at(-1), false);
});

test('a replacement that failed in one sheet is drawn in the next one', async () => {
  const areas = new Areas({ report() {} });
  let broken = true;
  areas.commands(module('one'), 'sheet').replace(() => { if (broken) throw Error('broken'); });
  areas.start();
  const read = { ready: async () => {} }, first = drawable(areas, instance('sheet', { ...read }));
  await settled();
  areas.resettle(); await settled();
  assert.deepEqual(first.drawn, [], 'The sheet it failed in keeps the content of the table.');
  broken = false;
  const second = drawable(areas, instance('sheet', { ...read }));
  await settled();
  assert.deepEqual(second.drawn, ['one']);
});

test('types wait for a document whose type is known only after it is read', async () => {
  const areas = new Areas(), heard = [];
  const item = type => { const row = instance('sheet', { system: 'system', ready: async () => { await null; row.type = type; } }); return row; };
  areas.start();
  areas.commands(module('system'), 'sheet').replace(() => {});
  const api = areas.commands(module('one'), 'sheet');
  api.onOpen(() => heard.push('weapon'), { types: ['weapon'] });
  api.onOpen(() => heard.push('spell'), { types: ['spell'] });
  const weapon = drawable(areas, item('weapon'));
  await settled();
  assert.deepEqual(heard, ['weapon']);
  assert.deepEqual(weapon.drawn, ['system']);
  areas.chosen = () => 'two';
  areas.commands(module('two'), 'sheet').replace(['weapon'], () => {});
  assert.deepEqual(weapon.drawn, ['two']);
  const drawn = [], next = drawable(areas, item('weapon')), other = drawable(areas, item('spell'));
  next.cover = on => { drawn.push([...next.drawn, on]); };
  await settled();
  assert.deepEqual([next.drawn, other.drawn, drawn], [['two'], ['system'], [['two', true]]], 'One replacement, chosen once.');
  assert.deepEqual(heard, ['weapon', 'weapon', 'spell']);
  const gone = areas.attach(item('weapon'));
  areas.detach(gone);
  await settled();
  assert.equal(heard.length, 3, 'A sheet closed while it was read hears nothing.');
});

test('menu entries reach their audience and only what "when" accepts', async () => {
  const labels = role => {
    const areas = new Areas({ role, report() {} }), api = areas.commands(module('one'), 'tokens');
    api.addMenu('GM entry', () => {});
    api.addMenu({ label: 'All', for: 'everyone', run() {} });
    api.addMenu({ label: 'Never', for: 'everyone', when: () => false, run() {} });
    api.addMenu({ label: 'Broken', for: 'everyone', when: () => { throw Error('x'); }, run() {} });
    return areas.menu('tokens', () => ({ token: { id: 't' } })).map(entry => entry.label);
  };
  assert.deepEqual([labels('gm'), labels('player'), labels('streamer')], [['GM entry', 'All'], ['All'], []]);
});

test('an area has only the commands that make sense in it', () => {
  const areas = new Areas(), one = module('one');
  assert.equal('replace' in areas.commands(one, 'tokens'), false);
  assert.equal('addTab' in areas.commands(one, 'sheet'), false);
  assert.equal('addTab' in areas.view(one, areas.attach(instance('sheet'))), true);
  assert.deepEqual(Object.keys(areas.view(one, areas.attach(instance('message')))).toSorted(), ['addButton', 'addSection']);
});

test('buttons are checked once, with the place in the message', () => {
  const run = () => {};
  assert.deepEqual(readButton('x', 'Label', run), { for: 'gm', label: 'Label', run });
  assert.equal(readButton('x', { label: 'A', run, key: 'shift + ctrl + f' }).key, 'Control+Shift+F');
  for (const given of [undefined, { label: 'A' }, { label: ' ', run }, { label: 'A', run, colour: 1 }, { label: 'A', run, for: 'all' }, { label: 'A', run, when: 1 }, { label: 'A', run, badge: {} }, { label: 'A', run, key: 'Hyper+F' }])
    assert.throws(() => readButton('api.sheet.addButton', given), error => error.code === 'invalid_data' && error.message.startsWith('api.sheet.addButton'));
  assert.throws(() => readSection('x', run, { position: 'left' }), { code: 'invalid_data' });
  assert.throws(() => readTools('x', Array.from({ length: 13 }, (_, id) => ({ id: String(id), label: 'A' }))), { code: 'limit' });
  assert.throws(() => readTools('x', [{ id: 'a', label: 'A' }, { id: 'a', label: 'B' }]), { code: 'invalid_data' });
});

test('a module adds up to 40 buttons and entries; removing one frees its place', () => {
  const areas = new Areas(), api = areas.commands(module('one'), 'tokens');
  const handles = Array.from({ length: 40 }, (_, index) => api.addMenu(`Entry ${index}`, () => {}));
  assert.throws(() => api.addMenu('One more', () => {}), { code: 'limit' });
  handles[0].remove(); handles[0].remove();
  api.addMenu('One more', () => {});
  assert.throws(() => api.addMenu('And another', () => {}), { code: 'limit' });
});

test('a streamer only sees what is for everyone', () => {
  assert.deepEqual(['gm', 'player', 'everyone'].map(who => reaches(who, 'streamer', false)), [false, false, true]);
  assert.equal(reaches('everyone', 'streamer'), false);
  assert.equal(reaches('player', 'gm'), false);
});

test('a roll already in the chat is not new to a module that starts later', async () => {
  const areas = new Areas(), heard = [], message = id => instance('message', { rolled: true, describe: () => ({ id }) });
  areas.start();
  areas.attach(message('before'));
  areas.add(module('late'), 'message', 'roll', { run: ({ id }) => { heard.push(id); } });
  areas.attach(message('after'));
  await settled();
  assert.deepEqual(heard, ['after']);
});
