"""The application ships English only; every other language comes from a package."""
from pathlib import Path
import re

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[1]
SUFFIXES = {'.py', '.js', '.mjs', '.cjs', '.html', '.css'}
SKIPPED = {'node_modules', 'vendor', 'tests', '__pycache__', 'dist', 'built'}
ALLOWED = {
    # Installer and launcher texts, needed before any package exists.
    'scripts/launcher/languages.py',
    # Tags already signed inside published packages; data, not interface text.
    'gravewright/web/static/gravewright_web/inside/package-tags.js',
    # Recognizes the default texts saved by earlier versions.
    'gravewright/administration/migrations/0003_untouched_privacy_defaults.py',
    # Measures the tallest glyphs of a font.
    'gravewright/maps/frontend/features/drawing/model/drawing.js',
}
TRANSLATED = re.compile(r'[ãõçáéíóúâêôñ¿¡]', re.IGNORECASE)
LANGUAGE = re.compile(r'''(["'`])(?:pt|es|fr|pt[-_]br|pt[-_]pt|es[-_][a-z]{2}|fr[-_][a-z]{2})\1''', re.IGNORECASE)


def fixed_language(text):
    """The first line naming a specific language or holding translated text."""
    for number, line in enumerate(text.splitlines(), 1):
        if TRANSLATED.search(line) or LANGUAGE.search(line):
            return f'{number}: {line.strip()[:120]}'
    return None


def core_files():
    for folder in ('api', 'config', 'gravewright', 'scripts'):
        for path in sorted((ROOT / folder).rglob('*')):
            relative = path.relative_to(ROOT)
            if (path.suffix in SUFFIXES and not SKIPPED.intersection(relative.parts)
                    and not path.name.startswith('test') and '.test.' not in path.name
                    and relative.as_posix() not in ALLOWED):
                yield relative.as_posix(), path


class EnglishCoreTests(SimpleTestCase):
    def test_no_language_is_fixed_in_the_core(self):
        found = {name: line for name, path in core_files()
                 if (line := fixed_language(path.read_text(encoding='utf-8')))}
        self.assertEqual(found, {}, 'Use the translation function with the English text; '
                                    'translations belong to a language package.')

    def test_the_check_recognizes_fixed_languages(self):
        for text in ("locale === 'pt-BR' ? 'Salvar' : 'Save'", 'if language == "es":',
                     "locale.startsWith('pt')", '<b>Configurações</b>'):
            self.assertIsNotNone(fixed_language(text), text)
        for text in ("t('Save')", 'const description = translate(values)'):
            self.assertIsNone(fixed_language(text), text)

    def test_every_allowed_file_still_exists(self):
        self.assertEqual([name for name in sorted(ALLOWED) if not (ROOT / name).is_file()], [])
