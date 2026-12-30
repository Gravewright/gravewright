import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';

registerHooks({ resolve(specifier, context, next) {
  const app = specifier.match(/^\/static\/(gravewright_(\w+))\/(.+)$/);
  return next(app ? pathToFileURL(resolve(import.meta.dirname, `../../gravewright/${app[2]}/static/${app[1]}/${app[3]}`)).href : specifier, context);
} });
globalThis.location = new URL('http://table.test/game/1');
const { createPdf } = await import('../../gravewright/modules/static/gravewright_modules/pdf.js');
const { searchPdf, searchable } = await import('../../gravewright/journals/static/gravewright_journals/pdf.js');
const { Lifetime } = await import('../../gravewright/modules/static/gravewright_modules/lifetime.js');

const paper = pages => ({ numPages: pages.length, asked: [], getPage(number) { this.asked.push(number);
  return Promise.resolve({ getTextContent: async () => ({ items: pages[number - 1].map(str => ({ str, hasEOL: true })) }) }); } });

test('the search ignores case, accents and line breaks, and reads each page once', async () => {
  const pdf = paper([['Dragão', 'vermelho'], ['Feitiço'], ['dragao VERMELHO']]), texts = new Map();
  assert.deepEqual(await searchPdf(pdf, ' DRAGÃO  vermelho ', texts), [1, 3]);
  assert.deepEqual(await searchPdf(pdf, 'feitico', texts), [2]);
  assert.deepEqual(await searchPdf(pdf, '  ', texts), []);
  assert.deepEqual(pdf.asked, [1, 2, 3]);
  assert.equal(searchable('Ação\n  rápida'), 'acao rapida');
});
test('a new search stops the one before it', async () => {
  const scope = new AbortController();
  scope.abort();
  await assert.rejects(searchPdf(paper([['a']]), 'a', new Map(), scope.signal), { name: 'AbortError' });
});
test('api.pdf refuses wrong sources and keeps errors in the API codes', async () => {
  const life = new Lifetime(() => {}), asked = [];
  const download = async url => { asked.push(url); throw Object.assign(new Error('gone'), { name: 'AbortError' }); };
  const pdf = createPdf({ module: { life }, url: path => `http://table.test/package/${path}`, download, screen: {}, report() {} });
  for (const source of [undefined, '', 4, {}, 'https://elsewhere.test/book.pdf', 'javascript:alert(1)', '//elsewhere.test/book.pdf'])
    await assert.rejects(pdf.read(source), { code: 'invalid_data' }, String(source));
  assert.deepEqual(asked, []);
  // A failed reading gives its place back: more attempts than the limit of open PDFs.
  for (let index = 0; index < 10; index++) await assert.rejects(pdf.read('books/lore.pdf'), { code: 'cancelled' });
  assert.equal(asked[0], 'http://table.test/package/books/lore.pdf');
  await assert.rejects(pdf.read('/game/journal/asset/7'), { code: 'cancelled' });
  assert.equal(asked.at(-1), 'http://table.test/game/journal/asset/7');
  assert.throws(() => pdf.open({ source: 'a.pdf', zoom: 2 }), { code: 'invalid_data' });
  assert.throws(() => pdf.show(null, 'a.pdf'), { code: 'invalid_data' });
  await life.close();
  await assert.rejects(pdf.read('a.pdf'), { code: 'stale_context' });
});
