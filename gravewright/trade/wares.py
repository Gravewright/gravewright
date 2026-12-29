"""What a GM can put in a stock: equipment with its price, whatever the system.

A system's trade rules decide when they exist. Without them the host reads the price that an
item states and tells equipment from powers, classes and creature actions by the item types.
"""

import math
import re
import unicodedata
from fractions import Fraction

UNIT = 100
LARGEST = 10 ** 14
# "15", "1,500 gp", "1.500 PO", "$200", "10 gp per day": a number and the word after it.
_PRICE = re.compile(r'[^\w.,+-]*(?:[^\W\d_]{1,4}\s*[$.:]?\s*)?'
                    r'(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?)(?![\d.,]*\d)\s*([^\W\d_]*)(?!\w|\s*[-–+*/x×]?\s*\d)')
# Usual abbreviations, for coins that the system does not name. Upper case "PP" is silver in
# Portuguese and Spanish; lower case "pp" is platinum in English.
_COINS = {'cp': 1, 'sp': 10, 'ep': 50, 'gp': 100, 'pp': 1000, 'pc': 1, 'pe': 50, 'po': 100, 'pl': 1000, 'ppt': 1000}
_SPELLED = {'PP': 10}
_PRICES = ('price', 'preco', 'precio', 'cost', 'custo', 'costo', 'coste', 'valor')
_AMOUNTS = ('value', 'amount', 'quantity', 'valor')
_UNITS = ('unit', 'currency', 'denomination', 'coin', 'moeda', 'moneda')
_GOODS = ('weapon', 'armor', 'armour', 'shield', 'equip', 'gear', 'item', 'consumable', 'ammo', 'ammunition', 'tool',
          'vehicle', 'treasure', 'loot', 'potion', 'container', 'backpack', 'device', 'object', 'good', 'commodity',
          'merchandise', 'supply', 'supplies', 'trinket', 'mount', 'jewel', 'clothing', 'cyberware', 'drug', 'explosive',
          'arma', 'armadura', 'escudo', 'consumi', 'ferramenta', 'herramienta', 'veiculo', 'vehiculo', 'tesouro', 'tesoro',
          'pocao', 'pocion', 'municao', 'municion', 'objeto', 'mercadoria', 'mercancia')
_NOT_GOODS = ('spell', 'feat', 'class', 'subclass', 'race', 'racial', 'species', 'ancestry', 'heritage', 'lineage',
              'background', 'effect', 'skill', 'edge', 'hindrance', 'power', 'talent', 'trait', 'ability', 'action',
              'mastery', 'property', 'proficiency', 'specialization', 'condition', 'move', 'magia', 'hechizo', 'talento',
              'clase', 'raca', 'raza', 'especie', 'antecedente', 'efeito', 'efecto', 'pericia', 'habilidade', 'habilidad',
              'poder', 'traco', 'rasgo', 'acao', 'accion')


def folded(value):
    text = unicodedata.normalize('NFD', str(value))
    return ''.join(letter for letter in text if not unicodedata.combining(letter)).casefold()


def _has(kind, starts):
    text = f"{kind['id']} {kind.get('label') or ''}"
    words = re.findall(r'[a-z]+', folded(re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', text)))
    return any(word.startswith(starts) for word in words)


def sold_types(rule, types):
    """Item types that are equipment, or None when every item is accepted."""
    if rule:
        kept = [row.get('types') for row in rule['items']]
        if None not in kept:
            return list(dict.fromkeys(kind for kinds in kept for kind in kinds))
    return [row['id'] for row in types if not _has(row, _NOT_GOODS)] if types else None


def read(data, path):
    for key in path.split('.'):
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _number(text):
    """The number without thousands separators, written as 1,500.50 or as 1.500,50."""
    if re.fullmatch(r'[1-9]\d{0,2}(,\d{3})+(\.\d+)?', text):
        return text.replace(',', '')
    if re.fullmatch(r'[1-9]\d{0,2}(\.\d{3})+(,\d+)?', text):
        return text.replace('.', '').replace(',', '.')
    return text.replace(',', '.')


def _worth(unit, units, value):
    """The exact spelling wins, then the system's coins, then the usual ones."""
    if not unit:
        return value
    for found in (units.get(unit), _SPELLED.get(unit),
                  {key.casefold(): worth for key, worth in units.items()}.get(unit.casefold()), _COINS.get(unit.casefold())):
        if found:
            return found
    return value


def amount(value, units, worth=UNIT):
    """One stated price in hundredths, or None when it is not a price."""
    if isinstance(value, dict):
        keys = {folded(key): key for key in value if isinstance(key, str)}
        number = next((value[keys[name]] for name in _AMOUNTS if name in keys), None)
        if number is not None:
            unit = next((value[keys[name]] for name in _UNITS if isinstance(value.get(keys.get(name)), str)), '')
            return amount(f'{number} {unit}' if unit and isinstance(number, (int, float, str)) else number, units, worth)
        # A purse, such as {"gp": 1, "sp": 5}.
        coins = [(key, held) for key, held in value.items() if held not in (0, '', None)]
        if not coins or any(not isinstance(key, str) or key.casefold() not in {*_COINS, *(name.casefold() for name in units)}
                            for key, _ in coins):
            return None
        parts = [amount(f'{held} {key}', units, worth) if isinstance(held, (int, float, str)) else None for key, held in coins]
        return None if None in parts else sum(parts)
    unit = ''
    if isinstance(value, str):
        found = _PRICE.match(value.strip()[:80])
        if not found:
            return None
        text, unit = _number(found[1]), found[2]
    elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    else:
        text = repr(value)
    number = Fraction(text)
    result = math.floor(number * _worth(unit, units, worth))
    return result if 0 <= result <= LARGEST else None


def stated(rule, data):
    """The field where this item says its price: the system's own, or one with a usual name."""
    source = (rule or {}).get('price')
    if source:
        return read(data, source['path'])
    level = [data]
    for _ in range(4):
        rows = [(folded(key), value) for row in level for key, value in row.items() if isinstance(key, str)]
        for name in _PRICES:
            found = next((value for key, value in rows if key == name and value not in (None, '')), None)
            if found is not None:
                return found
        level = [value for _, value in rows if isinstance(value, dict)][:64]
    return None


def price(rule, data):
    """An item's price in hundredths, or None when its document does not say it."""
    source = (rule or {}).get('price') or {}
    return amount(stated(rule, data), source.get('units', {}), source.get('value', UNIT))


def listing(who, rule):
    """The campaign's own equipment and what its compendiums sell, with where each comes from.

    A compendium also keeps the attacks of creatures as weapons. They have no price, so when any
    compendium states prices, only entries that state one are for sale.
    """
    from gravewright.compendiums.catalog import KINDS, available
    from gravewright.compendiums.models import Pack
    from gravewright.compendiums.services import visible_entries
    from gravewright.items.models import Item
    from gravewright.items.services import access, types
    known = types(who.campaign.system, campaign_id=who.campaign_id)
    sold = sold_types(rule, known)
    # Types that do not say what they are count as equipment only with a price.
    plain = {kind['id'] for kind in known if rule or _has(kind, _GOODS)}

    def fits(kind):
        return sold is None or kind in sold

    def row(name, origin, kind, data, source):
        return {'name': str(name), 'from': origin, 'type': kind, 'price': price(rule, data), 'source': source}
    own = [row(item.name, '', item.type, item.data, {'itemId': str(item.pk)})
           for item in Item.objects.filter(campaign_id=who.campaign_id) if fits(item.type) and access(item, who)]
    for pack in Pack.objects.filter(campaign_id=who.campaign_id):
        if pack.system_id and pack.system_id != who.campaign.system:
            continue
        for entry in visible_entries(who, pack).filter(kind='item').only('pk', 'name', 'data'):
            data = entry.data if isinstance(entry.data, dict) else {}
            if fits(data.get('type')):
                own.append(row(entry.name, pack.name, data.get('type') or '', data.get('data') or {},
                               {'packId': str(pack.pk), 'id': str(entry.pk)}))
    found = []
    for key, base, collection, pack in available(who):
        if KINDS[pack['type']] != 'item':
            continue
        origin = f"{collection.get('name', base.name)} / {pack.get('label', pack.get('name', pack.get('id')))}"
        for entry in pack['entries']:
            if not isinstance(entry, dict) or not fits(entry.get('type')):
                continue
            data = entry.get('data') if isinstance(entry.get('data'), dict) else {}
            states = stated(rule, data) not in (None, '', 0, '0')
            if not states and plain and entry.get('type') not in plain:
                continue
            found.append((states, row(
                entry.get('name', entry.get('title', '')), origin, str(entry.get('type', '')), data,
                {'packId': key, 'id': str(entry.get('id'))})))
    priced = any(states for states, _ in found)
    # Some collections repeat an entry; rows that read the same are offered once.
    unique = {(ware['name'], ware['from'], ware['type'], ware['price']): ware
              for states, ware in reversed(found) if states or not priced}
    return own + list(reversed(unique.values()))
