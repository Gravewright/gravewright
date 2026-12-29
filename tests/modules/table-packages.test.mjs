import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';

registerHooks({ resolve(specifier, context, next) {
  return specifier.startsWith('/static/gravewright_web/')
    ? next(new URL(`../../gravewright/web${specifier}`, import.meta.url).href, context) : next(specifier, context);
} });
const { activeSystemPackage, tablePackages } = await import('../../gravewright/modules/static/gravewright_modules/table-packages.js');

const dice = { id: 'dice', version: '1' };
const translator = { id: 'translator', version: '1', locales: {} };
const savage = { id: 'savage', version: '2', system: {} };
const older = { ...savage, version: '1' };
const dnd = { id: 'dnd', version: '1', system: {} };
const packages = [dice, dnd, older, savage, translator];

test('system customization uses only the selected active exact release', () => {
  assert.equal(activeSystemPackage(packages, 'savage', [older]), older);
  assert.equal(activeSystemPackage(packages, 'savage', [savage]), savage);
  assert.equal(activeSystemPackage(packages, 'savage', [dnd]), undefined);
  assert.equal(activeSystemPackage(packages, 'dice', [dice]), undefined);
  assert.equal(activeSystemPackage(packages, 'savage'), undefined);
  assert.equal(activeSystemPackage([{...savage, revoked:true}], 'savage', [savage]), undefined);
  assert.equal(activeSystemPackage([{...savage, django:{}}], 'savage', [savage]), undefined);
});

test('systems have their own section; modules and languages are listed', () => {
  assert.deepEqual(tablePackages(packages, 'savage', [savage]), [dice, translator]);
  assert.deepEqual(tablePackages(packages, 'savage'), [dice, translator]);
  assert.deepEqual(tablePackages(packages, '', [savage, dnd]), [dice, translator]);
});
test('a package has one row: the release in use, or the newest one', () => {
  const [first, second, tenth] = ['0.1.4', '0.1.9', '0.1.10'].map(version => ({ id: 'dice', version }));
  const rows = [first, tenth, second, translator];
  assert.deepEqual(tablePackages(rows, 'savage'), [tenth, translator]);
  assert.deepEqual(tablePackages(rows, 'savage', [second, translator]), [second, translator]);
  assert.deepEqual(tablePackages([{ ...tenth, revoked: true }, second], 'savage'), [second]);
});
test('django apps are server-wide and never table modules', () => {
  const app = { id: 'app', version: '1', django: {} };
  assert.deepEqual(tablePackages([dice, app], 'savage'), [dice]);
});
test('compendium modules for another system are listed only while selected', () => {
  const book = { id: 'book', version: '1', content: { compendiums: ['book.json'], requiresSystem: { id: 'dnd' } } };
  const lore = { id: 'lore', version: '1', content: { compendiums: ['lore.json'] } };
  assert.deepEqual(tablePackages([book, lore], 'dnd', []), [book, lore]);
  assert.deepEqual(tablePackages([book, lore], 'savage', []), [lore]);
  assert.deepEqual(tablePackages([book, lore], 'savage', [book]), [book, lore]);
});
test('activation failures are explained in the interface language', async () => {
  const { activationMessage } = await import('../../gravewright/modules/static/gravewright_modules/table-packages.js');
  const show = (code, locale) => {
    const messages = locale === 'en' ? {} : JSON.parse(readFileSync(new URL(`../fixtures/locales/${locale}.json`, import.meta.url), 'utf8'));
    globalThis.window = Object.assign(new EventTarget(), { gravewrightLocale: { id: locale, messages } });
    try { return activationMessage({ code }); } finally { delete globalThis.window; }
  };
  assert.match(show('system_required', 'pt-BR'), /exige outro sistema/);
  assert.match(show('incompatible_content', 'es'), /tipos de documento/);
  assert.match(show('unexpected', 'en'), /could not be changed/);
});
