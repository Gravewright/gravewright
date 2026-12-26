import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createMessages } from '../../gravewright/web/static/gravewright_web/messages.js';

const catalog = locale => JSON.parse(readFileSync(new URL(`../fixtures/locales/${locale}.json`, import.meta.url), 'utf8'));
const fill = message => message.replace(/\{([A-Za-z0-9_.]+)\}/g, (_, name) => `<${name}>`);

// Each of these also matches a shorter message, which used to translate only a part of it.
const phrases = [
  "Move {action} down",
  "Move {action} up",
  "Remove {0} drawings from this layer? You can undo this action.",
  "Remove {count} selected object(s)?",
  "Remove {deck}? All its cards in hands, discard and table will be deleted.",
  "Version {version}",
  "Version {version} is installed. Remove it before installing {target}.",
  "Wall samples: {0}/{1} (minimum)",
  "{author}: {label}: {total}",
  "{count} matching images",
  "{field}: enter a whole number from {min} to {max}.",
  "Remove “{name}” from this campaign? This also removes it from other projects and scenes that use it.",
];

for (const locale of ['pt-BR', 'es']) {
  test(`a longer message is never half translated by a shorter one in ${locale}`, () => {
    const messages = catalog(locale);
    for (const order of [Object.entries(messages), Object.entries(messages).reverse()]) {
      const translate = createMessages(Object.fromEntries(order));
      for (const phrase of phrases) assert.equal(translate(fill(phrase)), fill(messages[phrase]), phrase);
    }
  });
}

test('the exact message comes before a message with parameters', () => {
  const translate = createMessages({ 'Version {version}': 'Versão {version}', 'Version notes': 'Notas da versão' });
  assert.equal(translate('Version notes'), 'Notas da versão');
  assert.equal(translate('  Version 2 '), '  Versão 2 ');
  assert.equal(translate('Authored text'), undefined);
});

test('parameter values are inserted literally', () => {
  assert.equal(createMessages({ 'Open {name}': 'Abrir {name}' })('Open $& {x}'), 'Abrir $& {x}');
});
