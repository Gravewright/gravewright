"""The application ships English only; every other language comes from a package."""
from pathlib import Path
import re

from django.test import SimpleTestCase
from jinja2 import Environment, nodes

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


def untranslated_labels(source):
    """Literal texts that a template lists and prints without translating.

    Text written in the markup is translated when the template compiles; a text
    kept in a list, such as ``[('draft', 'Draft')]``, needs ``tr`` when printed.
    """
    tree = Environment().parse(source)
    lists = {node.target.name: node.node for node in tree.find_all(nodes.Assign)
             if isinstance(node.target, nodes.Name)}
    texts = {}
    for loop in tree.find_all(nodes.For):
        rows = lists.get(loop.iter.name) if isinstance(loop.iter, nodes.Name) else loop.iter
        if not isinstance(rows, (nodes.List, nodes.Tuple)) or not isinstance(loop.target, nodes.Tuple):
            continue
        for index, target in enumerate(loop.target.items):
            for row in rows.items:
                if isinstance(row, nodes.Tuple) and index < len(row.items):
                    value = getattr(row.items[index], 'value', None)
                    if isinstance(value, str) and value[:1].isupper():
                        texts.setdefault(target.name, set()).add(value)
    # A key or an icon name inside a data attribute is not shown to anybody.
    key = re.compile(r'\bdata-[\w-]+="$')
    for output in tree.find_all(nodes.Output):
        before = ''
        for node in output.nodes:
            if isinstance(node, nodes.Name) and node.name in texts and not key.search(before):
                yield node.name, sorted(texts[node.name])[0]
            before = node.data if isinstance(node, nodes.TemplateData) else ''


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

    def test_labels_listed_in_templates_are_translated(self):
        found = {}
        for path in sorted((ROOT / 'gravewright').glob('*/jinja2/**/*.html')):
            labels = list(untranslated_labels(path.read_text(encoding='utf-8')))
            if labels:
                found[path.name] = labels
        self.assertEqual(found, {}, 'Print the label with tr(label).')

    def test_the_label_check_recognizes_a_missing_translation(self):
        loop = "{% for id, label in [('draft', 'Draft')] %}<b data-id=\"{{ id }}\">{{ LABEL }}</b>{% endfor %}"
        self.assertEqual(list(untranslated_labels(loop.replace('LABEL', 'label'))), [('label', 'Draft')])
        self.assertEqual(list(untranslated_labels(loop.replace('LABEL', 'tr(label)'))), [])
