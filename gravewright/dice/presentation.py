"""Display dice metadata without evaluating expressions or changing saved rolls."""
from functools import lru_cache
from math import floor

from .grammar.compiler import children, compile_expression
from .grammar.errors import RollError
from .grammar.parser import Parser


@lru_cache(maxsize=256)
def _is_formula_label(label):
    if not label or len(label) > 512:
        return False
    try:
        stack = [compile_expression(Parser(label).parse())]
    except RollError:
        return False
    while stack:
        node = stack.pop()
        if node['kind'] == 'dice':
            return True
        stack.extend(children(node))
    return False


def roll_title(label, expression):
    """A formula used as a title follows the actual roll; authored names stay intact."""
    return expression if expression and _is_formula_label(label) else label


def roll_total(value):
    """Totals are shown whole, rounded down like the floor function; the saved roll stays exact."""
    return floor(value) if isinstance(value, float) else value


def roll_icon(result):
    """Choose from the confirmed roll plan, including modifiers and repeated terms."""
    kinds = set()
    for term in result.get('rolls', []):
        initial = term.get('plan', {}).get('initial', {})
        kinds.add(initial.get('sides') if initial.get('kind') == 'standard-pool' else None)
    if len(kinds) != 1:
        return 'RpgDiceMixed'
    return {
        4: 'RpgDieFour', 6: 'RpgDieSix', 8: 'RpgDieEight',
        10: 'RpgDieTen', 12: 'RpgDieTwelve', 20: 'RpgDice',
        100: 'RpgDieTen',
    }.get(kinds.pop(), 'RpgDiceMixed')
