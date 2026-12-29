from functools import lru_cache
from pathlib import Path
from markupsafe import Markup, escape


RPG_ICONS = {
    'scenes': 'game-icons/lorc/treasure-map.svg',
    'actors': 'comigo/Human.svg',
    'journals': 'game-icons/delapouite/spell-book.svg',
    'items': 'game-icons/lorc/locked-chest.svg',
    'treasure': 'game-icons/skoll/open-treasure-chest.svg',
    'combat': 'game-icons/lorc/crossed-swords.svg',
    'cards': 'game-icons/lorc/poker-hand.svg',
    'dice': 'game-icons/delapouite/dice-twenty-faces-twenty.svg',
    'die-four': 'game-icons/skoll/d4.svg',
    'die-six': 'game-icons/delapouite/dice-six-faces-six.svg',
    'die-eight': 'game-icons/delapouite/dice-eight-faces-eight.svg',
    'die-ten': 'game-icons/skoll/d10.svg',
    'die-twelve': 'game-icons/skoll/d12.svg',
    'dice-mixed': 'game-icons/delapouite/rolling-dices.svg',
}
RPG_GLYPHS = {
    'RpgMap': 'scenes', 'RpgJournal': 'journals', 'RpgInventory': 'items', 'RpgTreasure': 'treasure',
    'RpgCombat': 'combat', 'RpgCards': 'cards', 'RpgDice': 'dice',
    'RpgDieFour': 'die-four', 'RpgDieSix': 'die-six', 'RpgDieEight': 'die-eight',
    'RpgDieTen': 'die-ten', 'RpgDieTwelve': 'die-twelve', 'RpgDiceMixed': 'dice-mixed',
}


def rpg_icon(name):
    """Template-owned RPG symbols; general interface controls keep their icons."""
    from gravewright.web.assets import static
    path = static('gravewright_web/vendor/rpg-icons/' + RPG_ICONS[name])
    return Markup('<span class="rpg-icon" aria-hidden="true" style="--rpg-icon:url(\'{}\')"></span>').format(escape(path))


@lru_cache(maxsize=128)
def icon(name, weight='regular', css='', scope=''):
    # Only template-owned names are accepted; no filesystem paths from requests.
    if not name.isalpha() or weight not in {'regular', 'bold', 'duotone'}:
        raise ValueError('Unknown icon')
    if scope not in {'', 'data-v-gwcondition', 'data-v-gwaudio', 'data-v-gwdice', 'data-v-gwpreset', 'data-v-gwtoolbar', 'data-v-gwentry'}:
        raise ValueError('Unknown scope')
    if name in RPG_GLYPHS:
        path = RPG_ICONS[RPG_GLYPHS[name]]
        svg = (Path(__file__).parent / 'static/gravewright_web/vendor/rpg-icons' / path).read_text(encoding='utf-8')
        # Render bundled monochrome originals in the control's current color.
        # Keep SVG roots for native widgets and scoped component styles.
        svg = svg.replace('fill="#fff"', 'fill="currentColor"')
        svg = svg.replace('<svg ', f'<svg width="1em" height="1em" data-rpg-icon="{RPG_GLYPHS[name]}" ', 1)
    else:
        svg = (Path(__file__).with_name('icons') / f'{name}-{weight}.svg').read_text(encoding='utf-8')
    return Markup(svg.replace('<svg ', f'<svg {scope} aria-hidden="true" data-ui-icon="{name}" class="{escape(css)}" ', 1))
