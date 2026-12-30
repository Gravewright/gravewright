import test from 'node:test';
import assert from 'node:assert/strict';
import { createStyles, mergeRules, scopeSheet, styler } from '../../gravewright/modules/static/gravewright_modules/styles.js';
import { Lifetime } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';

// What the browser does with this CSS is checked in tests/e2e/module_api.py.
const BASE = 'http://table.test/packages/m/css/look.css';
const scoped = text => scopeSheet(text, '.item', BASE).replace(/\s+/g, ' ');

test('a file is nested under its item and :scope is the item', () => {
  assert.equal(scoped(':scope { color: red } :scope:hover, .a > :scope { top: 0 } p { margin: 0 }'),
    '.item { & { color: red } &:hover, .a > & { top: 0 } p { margin: 0 } }');
  assert.equal(scoped('@media (width > 1px) { :scope { color: red } }'), '.item { @media (width > 1px) { & { color: red } } }');
  assert.equal(scoped('a::before { content: ":scope } {"; } :scoped { top: 0 }'), '.item { a::before { content: ":scope } {"; } :scoped { top: 0 } }');
});

test('names of the page stay outside and an unbalanced file does not leave its item', () => {
  assert.equal(scoped('@charset "utf-8"; @keyframes pulse { to { opacity: 0 } } p { top: 0 }'), '@keyframes pulse { to { opacity: 0 } } .item { p { top: 0 } }');
  assert.equal(scoped('p { top: 0 } } body { display: none }'), '.item { p { top: 0 } body { display: none } }');
  assert.equal(scoped('/* } */ p { top: 0'), '.item { p { top: 0} }');
  assert.throws(() => scoped('@import "other.css"; p { top: 0 }'), { code: 'invalid_data' });
});

test('addresses are read from the file, not from the page', () => {
  assert.match(scoped('p { background: url(../img/a.png) }'), /url\("http:\/\/table\.test\/packages\/m\/img\/a\.png"\)/);
  assert.match(scoped('p { background: url("a b.png") }'), /css\/a%20b\.png"\)/);
  assert.match(scoped('p { background: url(data:image/png;base64,AA==) } b { top: 0 }'), /url\("data:image\/png;base64,AA=="\) } b { top: 0 }/);
  assert.match(scoped("p { filter: url('#glow') }"), /url\("#glow"\)/);
});

test('rules add up, states merge and null takes one away', () => {
  const first = mergeRules({}, { color: 'red', opacity: .5, hover: { color: 'blue' } });
  assert.deepEqual(first, { color: 'red', opacity: '0.5', hover: { color: 'blue' } });
  assert.deepEqual(mergeRules(first, { color: null, position: 'fixed', hover: { top: 0 } }), { opacity: '0.5', position: 'fixed', hover: { color: 'blue', top: '0' } });
  for (const wrong of [{ color: {} }, { hover: 'red' }, { hover: { focus: {} } }, { width: NaN }]) assert.throws(() => mergeRules({}, wrong), { code: 'invalid_data' });
});

test('style answers the reference, refuses what is not a style and ends with the module', async () => {
  const life = new Lifetime(), look = createStyles({ life }).look(), handle = { style: styler(look, () => handle) };
  assert.equal(handle.style(null).style(), handle);
  for (const wrong of ['look.css', undefined, [], new Map()]) assert.throws(() => handle.style(wrong), { code: 'invalid_data' });
  await life.close();
  assert.throws(() => handle.style(null), { code: 'stale_context' });
});

test('the file loaded last wins, whichever arrives first', async () => {
  const head = [], before = globalThis.document;
  const node = () => ({ dataset: {}, before(other) { head.splice(head.indexOf(this), 0, other); }, remove() { head.splice(head.indexOf(this), 1); } });
  globalThis.document = { createElement: node, head: { append: row => head.push(row) },
    querySelector: text => head.find(row => text.includes(`"${row.dataset.gwRules}"`)), querySelectorAll: () => head };
  try {
    const arrive = {}, assets = { url: path => `http://table.test/${path}`, text: path => new Promise(resolve => { arrive[path] = () => resolve(`p { content: '${path}' }`); }) };
    const { api } = createStyles({ life: new Lifetime(), assets });
    const sheets = ['a.css', 'b.css', 'c.css'].map(path => api.load(path));
    for (const path of ['c.css', 'a.css', 'b.css']) { arrive[path](); await sheets.find(sheet => sheet.path === path).ready; }
    assert.deepEqual(head.map(row => /'(\w)\.css'/.exec(row.textContent)[1]), ['a', 'b', 'c']);
  } finally { globalThis.document = before; }
});
