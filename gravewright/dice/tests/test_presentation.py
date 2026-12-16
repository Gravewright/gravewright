from unittest import TestCase
from unittest.mock import patch

from gravewright.dice.engine import evaluate
from gravewright.dice.presentation import roll_icon, roll_title
from gravewright.web.iconography import icon


class RollPresentationTests(TestCase):
    def test_icons_follow_roll_plan_not_title_total_or_modifiers(self):
        for formula, glyph in [
            ('1d4', 'RpgDieFour'), ('4d6dl1 + 2', 'RpgDieSix'),
            ('2d8kh1', 'RpgDieEight'), ('1d10', 'RpgDieTen'),
            ('1d12', 'RpgDieTwelve'), ('1d20', 'RpgDice'),
            ('1d100', 'RpgDieTen'), ('1d4+2d4', 'RpgDieFour'),
            ('1d4+1d20', 'RpgDiceMixed'), ('4dF', 'RpgDiceMixed'),
            ('1d7', 'RpgDiceMixed'), ('2+3', 'RpgDiceMixed'),
        ]:
            with self.subTest(formula=formula):
                result = evaluate(formula, random_source=lambda: .5)
                self.assertEqual(roll_icon(result), glyph)
                self.assertIn('<svg', icon(glyph))

    def test_formula_titles_follow_expression_without_rerolling(self):
        with patch('gravewright.dice.grammar.runtime.Executor.execute', side_effect=AssertionError('Must not roll')):
            for title in ['4d6dl1', '1d20 + 5', 'max(1d6, 2)', '4dF']:
                self.assertEqual(roll_title(title, '1d4'), '1d4')
            for title in ['Ataque', 'Dano 2d6', 'Fireball (8d6)', '2026', '', '<b>1d4</b>']:
                self.assertEqual(roll_title(title, '1d4'), title)
