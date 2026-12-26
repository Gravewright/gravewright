import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

registerHooks({ resolve(specifier, context, next) {
  if (specifier.startsWith('/static/gravewright_')) {
    const domain = specifier.split('/')[2].replace('gravewright_', '');
    return { url: new URL(`../../gravewright/${domain}${specifier}`, import.meta.url).href, shortCircuit: true };
  }
  return next(specifier, context);
}, load(url, context, next) {
  // The window itself is covered in the browser; here only the wording runs.
  if (url.endsWith('/gravewright_table/modal.js')) return { format: 'module', shortCircuit: true, source: 'export function mountModal() {}' };
  return next(url, context);
} });
const { createTranslator } = await import('../../gravewright/modules/static/gravewright_modules/i18n.js');
const { describeImpact, localized } = await import('../../gravewright/web/static/gravewright_web/inside/update-impact.js');

const t = createTranslator({ catalog: {} }).t;
const empty = { stops: [], may: [], changes: [], missing: [] };
const describe = (impact, locale = 'en') => describeImpact({ ...empty, ...impact }, { t, locale });
const module = { id: 'dice', name: '3D Dice', version: '0.1.3', tables: ['The Frontier'] };

test('the summary counts each group and leaves out the empty ones', () => {
  const change = { kind: 'change', area: 'game', text: { en: 'Doors changed.' } };
  const view = describe({
    stops: [{ kind: 'package', ...module, newer: '0.2.0' }],
    changes: [change, change, { kind: 'texts', ...module, count: 1, newer: null }],
  });
  assert.equal(view.summary, 'Stop: 1 · Change: 3');
  assert.deepEqual(view.groups.map(group => group.key), ['stops', 'changes']);
  assert.deepEqual(view.groups[0].items[0], {
    text: '3D Dice 0.1.3 stops working. Active in: The Frontier.', note: 'Compatible version: 0.2.0' });
  assert.equal(view.groups[1].items[2].text, '3D Dice 0.1.3: 1 text stays in English. Active in: The Frontier.');
  assert.equal(view.groups[1].items[2].note, 'No newer version');
});

test('a removed API names the version that removed it', () => {
  const api = (...apis) => describe({ may: [{ kind: 'api', ...module, tables: [], state: 'removed', apis }] }).groups[0].items[0];
  assert.deepEqual(api({ name: 'i18n.register', version: '0.4.7' }), {
    text: '3D Dice 0.1.3 uses i18n.register, removed in 0.4.7. Not active in any table.', note: 'Marketplace unavailable' });
  assert.match(api({ name: 'a.b', version: '0.4.6' }, { name: 'c.d', version: '0.4.7' }).text, /removed APIs: a\.b \(0\.4\.6\), c\.d \(0\.4\.7\)\./);
});

test('only a complete reading may say that nothing is affected', () => {
  assert.equal(describe({}).summary, 'No installed module is affected.');
  const view = describe({ missing: [{ version: '0.4.7', reason: 'unpublished' }] });
  assert.equal(view.summary, '');
  assert.deepEqual(view.missing, ['Version 0.4.7 did not publish the list of changes.']);
});

test('changes use the reader\'s language, its base language, then English', () => {
  const text = { en: 'Doors.', pt: 'Portas.', 'pt-BR': 'Portas!' };
  assert.equal(localized(text, 'pt-BR'), 'Portas!');
  assert.equal(localized(text, 'pt-PT'), 'Portas.');
  assert.equal(localized(text, 'fr'), 'Doors.');
});
