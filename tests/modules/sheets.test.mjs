import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

const settled = () => new Promise(resolve => setTimeout(resolve));

test('an open sheet is read again when the connection returns, and tells only what changed', async t => {
  const names = ['window', 'document', 'location'], before = Object.fromEntries(names.map(name => [name, globalThis[name]]));
  t.after(() => { for (const name of names) if (before[name] === undefined) delete globalThis[name]; else globalThis[name] = before[name]; });
  globalThis.window = new EventTarget();
  globalThis.document ??= { querySelector: () => null, querySelectorAll: () => [], addEventListener() {} };
  const hook = registerHooks({ resolve: (specifier, context, next) => specifier.startsWith('/static/')
    ? { url: 'data:text/javascript,export const mountModal=()=>{};', shortCircuit: true } : next(specifier, context) });
  t.after(() => hook.deregister());
  const { Sheet } = await import('../../gravewright/modules/static/gravewright_modules/sheets.js');
  const { Lifetime } = await import('../../gravewright/modules/static/gravewright_modules/lifetime.js');
  let reads = 0, changes = 0, view = { id: 'hero', data: { health: 5 } };
  const element = Object.assign(new EventTarget(), { dataset: { actorId: 'hero' } });
  const sheet = new Sheet({ window: element, life: new Lifetime(), tableId: 'table', areas: { changed: () => { changes++; } } });
  sheet.instance = {}; sheet.read = async () => { reads++; return structuredClone(view); };
  const connected = async () => { window.dispatchEvent(new Event('gravewright:connected')); await settled(); };
  await connected();
  assert.equal(reads, 0, 'A sheet that was not read yet has nothing to refresh.');
  await sheet.ready(); await connected();
  assert.deepEqual([reads, changes], [2, 0]);
  view = { id: 'hero', data: { health: 2 } }; await connected();
  assert.deepEqual([changes, sheet.view.data.health], [1, 2]);
  const title = { textContent: 'Hero' }, labels = {};
  sheet.view.name = 'Hero';
  element.querySelector = () => title;
  element.setAttribute = (name, value) => { labels[name] = value; };
  element.getAttribute = () => { throw new Error('Accessible labels do not select rename behavior.'); };
  view = { ...view, name: 'Renamed hero' }; await connected();
  assert.equal(title.textContent, 'Renamed hero');
  assert.equal(labels['aria-label'], 'Renamed hero');
  title.textContent = 'Custom sheet heading';
  view = { ...view, name: 'Another name' }; await connected();
  assert.equal(title.textContent, 'Custom sheet heading', 'A custom heading retains its ownership.');
  assert.equal(labels['aria-label'], 'Renamed hero');
  sheet.close(); await connected();
  assert.equal(reads, 5);
});
