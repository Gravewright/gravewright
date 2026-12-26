"""The launcher shows the update analysis the VTT left for the installed version."""
import json
from pathlib import Path
import string
import tempfile
import unittest

from scripts.launcher import update_notice
from scripts.launcher.languages import LANGUAGES, UPDATE_NOTICE

ANALYSIS = {
    'currentVersion': '0.4.6', 'availableVersion': '0.4.7', 'missing': [],
    'stops': [{'kind': 'package', 'name': '3D Dice', 'version': '0.1.3', 'tables': ['The Frontier'], 'newer': '0.2.0'}],
    'may': [{'kind': 'api', 'name': 'Notes', 'version': '2.1.0', 'tables': [], 'state': 'removed',
             'apis': [{'name': 'i18n.register', 'version': '0.4.7'}]}],
    'changes': [{'kind': 'change', 'area': 'game', 'text': {'en': 'Doors.', 'pt-BR': 'Portas.'}}],
}


class UpdateNoticeTests(unittest.TestCase):
    def test_languages_have_the_same_texts_and_values(self):
        def fields(text):
            return sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)
        for language in LANGUAGES:
            self.assertEqual(set(UPDATE_NOTICE[language]), set(UPDATE_NOTICE['en']))
            for key, text in UPDATE_NOTICE[language].items():
                self.assertEqual(fields(text), fields(UPDATE_NOTICE['en'][key]), (language, key))

    def test_groups_name_packages_tables_and_versions(self):
        summary, groups = update_notice.describe(ANALYSIS, 'pt-BR')
        self.assertEqual(summary, 'Param: 1 · Podem parar: 1 · Mudam: 1')
        self.assertEqual(groups[0], ('Para de funcionar', [
            ('3D Dice 0.1.3 para de funcionar. Ativo em: The Frontier.', 'Versão compatível: 0.2.0')]))
        self.assertEqual(groups[1][1], [
            ('Notes 2.1.0 usa i18n.register, removida na 0.4.7. Não está ativo em nenhuma mesa.', 'Marketplace indisponível')])
        self.assertEqual(groups[2][1], [('Jogo: Portas.', '')])
        self.assertEqual(update_notice.describe(ANALYSIS, 'es')[1][2][1], [('Juego: Doors.', '')])
        quiet = {**ANALYSIS, 'stops': [], 'may': [], 'changes': []}
        self.assertEqual(update_notice.describe(quiet, 'en'), ('No installed module is affected.', []))
        missing = {**quiet, 'missing': [{'version': '0.4.7', 'reason': 'unpublished'}]}
        self.assertEqual(update_notice.describe(missing, 'en'), ('Version 0.4.7 did not publish the list of changes.', []))

    def test_only_a_complete_analysis_of_the_installed_version_is_shown(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'pyproject.toml').write_text('[project]\nversion = "0.4.6"\n', encoding='utf-8')
            self.assertIsNone(update_notice.read(root))
            target = root / 'data/launcher/update.json'
            target.parent.mkdir(parents=True)
            target.write_text(json.dumps(ANALYSIS), encoding='utf-8')
            self.assertEqual(update_notice.read(root), ANALYSIS)
            for content in ('{', '[]', '{}', json.dumps({**ANALYSIS, 'currentVersion': '0.4.5'}),
                            json.dumps({**ANALYSIS, 'stops': [{'kind': 'package'}]}),
                            json.dumps({**ANALYSIS, 'changes': 5}), ' ' * (update_notice.MAX_BYTES + 1)):
                with self.subTest(content=content[:20]):
                    target.write_text(content, encoding='utf-8')
                    self.assertIsNone(update_notice.read(root))


if __name__ == '__main__':
    unittest.main()
