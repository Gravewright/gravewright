import test from 'node:test';
import assert from 'node:assert/strict';
import { localizedNotes } from '../../gravewright/web/static/gravewright_web/inside/release-notes.js';

const notes = '# 1.0\n\n## English\n\nNew map.\n\n## Português\n\nMapa novo.\n\n## Français\n\nNouvelle carte.\n';

test('release notes use the reader\'s language when it is present, without a list of languages', () => {
  assert.match(localizedNotes(notes, 'pt-BR'), /Mapa novo/);
  assert.match(localizedNotes(notes, 'fr'), /Nouvelle carte/);
  assert.doesNotMatch(localizedNotes(notes, 'fr'), /New map|Mapa novo/);
});

test('release notes fall back to English', () => {
  assert.match(localizedNotes(notes, 'de'), /New map/);
  assert.doesNotMatch(localizedNotes(notes, 'de'), /Mapa novo|Nouvelle/);
});
