from unittest import TestCase
from unittest.mock import patch

from django.template.loader import render_to_string

from gravewright.dice.engine import evaluate
from gravewright.dice.presentation import roll_icon, roll_title, roll_total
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

    def test_totals_are_shown_without_decimals(self):
        for formula, shown in [
            ('1d12', '7'), ('1d12 + 2', '9'), ('1d12 / 2', '3'), ('1d12 * 1.5', '10'), ('1d12 - 7.5', '-1'),
            ('1d12 * 1000000000000000', '7000000000000000'),
        ]:
            with self.subTest(formula=formula):
                result = evaluate(formula, random_source=lambda: .5)
                roll = {'expression': formula, 'secret': False, 'result': result}
                for saved in (roll, {**roll, 'batch': [{'label': 'Value 1', 'result': result}]}):
                    page = render_to_string('gravewright_chat/message.html', {'message': {'pk': 1, 'text': '', 'metadata': {}, 'roll': saved}}, using='jinja2')
                    self.assertIn(f'<strong data-v-gwresult >{shown}</strong>', page)
        self.assertIs(roll_total(True), True)
