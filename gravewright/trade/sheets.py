"""Money and items in a character sheet, read and written as its system package declares.

The host knows no sheet. ``system.trade`` in the package manifest names where the coins
and the item lists are, what each coin is worth, how an item says its price and what an
owned item looks like. Without that declaration the table settles sheets by hand.

Amounts are hundredths of the system's main unit of currency, as everywhere in trade.
"""

import json
import math
import re
from copy import deepcopy
from fractions import Fraction
from uuid import uuid4

from gravewright.campaigns.catalog import get_ruleset
from gravewright.maps.services import MapError

UNIT = 100
LARGEST = 10 ** 14
# "15", "1,500 gp", "2.5 sp", "$200": one number and at most one word after it.
_PRICE = re.compile(r'[^\w.,-]*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)\s*([^\W\d_]*)\.?\s*')
_UNFIT = 'This item does not fit this sheet.'


def rules(campaign):
    """What the campaign's system declares, or None when its sheets are settled by hand."""
    return (get_ruleset(campaign.system, campaign_id=campaign.pk) or {}).get('trade')


def trades(rule, actor):
    return not rule.get('actorTypes') or actor.type in rule['actorTypes']


def _read(data, path):
    for key in path.split('.'):
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _write(data, path, value):
    *parents, last = path.split('.')
    for key in parents:
        if data.get(key) is None:
            data[key] = {}
        data = data[key]
        if not isinstance(data, dict):
            raise MapError(_UNFIT)
    data[last] = value


def _number(value):
    """A finite number as an exact fraction; an empty field is zero and other text is None."""
    if value is None or value == '':
        return Fraction(0)
    if isinstance(value, str):
        text = value.strip()
        if not re.fullmatch(r'-?\d{1,15}(\.\d{1,9})?', text):
            return None
        number = Fraction(text)
    elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    else:
        number = Fraction(repr(value) if isinstance(value, float) else value)
    return number if abs(number) <= LARGEST else None


def _plain(number, previous=None):
    """The number as the sheet keeps it: whole when it is, text when the field was text."""
    value = int(number) if number.denominator == 1 else round(float(number), 4)
    return str(value) if isinstance(previous, str) and previous else value


def price(rule, data):
    """An item's price in hundredths, or None when its document does not say it."""
    source = rule.get('price')
    if not source:
        return None
    value, worth = _read(data, source['path']), source.get('value', UNIT)
    if isinstance(value, str):
        found = _PRICE.fullmatch(value)
        if not found:
            return None
        text, unit = found.groups()
        if unit:
            worth = {key.casefold(): number for key, number in source.get('units', {}).items()}.get(unit.casefold())
        value = text.replace(',', '') if re.fullmatch(r'\d{1,3}(,\d{3})+(\.\d+)?', text) else text.replace(',', '.')
    elif value is None:
        return None
    number = _number(value)
    if number is None or number < 0 or worth is None:
        return None
    amount = math.floor(number * worth)
    return amount if amount <= LARGEST else None


def lot(rule, data):
    """How many pieces one purchase holds, such as twenty arrows."""
    number = _number(_read(data, rule['lot'])) if rule.get('lot') else None
    return max(1, min(1_000_000, math.floor(number))) if number else 1


def step(rule):
    """The smallest amount the system's coins can hand over."""
    return 1 if any(coin.get('fraction') for coin in rule['coins']) else min(coin['value'] for coin in rule['coins'])


class Purse:
    """The coins of one sheet. Paying breaks at most one coin and never changes the others."""

    def __init__(self, rule, data):
        self.data, self.coins = data, sorted(rule['coins'], key=lambda coin: -coin['value'])
        self.held = []
        for coin in self.coins:
            number = _number(_read(data, coin['path']))
            if number is None or number < 0:
                raise MapError('The money in this sheet is not a number.')
            self.held.append(number if coin.get('fraction') else Fraction(math.floor(number)))
        # What a sheet with a part of a whole coin holds beyond it is kept, never spent.
        self.rest = [_number(_read(data, coin['path'])) - held for coin, held in zip(self.coins, self.held, strict=True)]

    @property
    def total(self):
        return math.floor(sum(held * coin['value'] for coin, held in zip(self.coins, self.held, strict=True)))

    def _take(self, index, amount):
        coin = self.coins[index]
        most = Fraction(amount, coin['value'])
        return most if coin.get('fraction') else Fraction(math.floor(most))

    def pay(self, amount):
        if self.total < amount:
            raise MapError('This character does not have enough money.')
        for index, coin in enumerate(self.coins):
            count = min(self.held[index], self._take(index, amount))
            self.held[index] -= count
            amount -= count * coin['value']
        if amount > 0:
            index = max(index for index, held in enumerate(self.held) if held > 0)
            self.held[index] -= 1
            self._hand(self.coins[index]['value'] - amount, self.coins[index]['value'])
        self._store()

    def receive(self, amount):
        self._hand(amount)
        self._store()

    def _hand(self, amount, below=None):
        """Hand over coins up to the main unit, largest first; larger ones only if nothing else exists."""
        usable = [index for index, coin in enumerate(self.coins) if below is None or coin['value'] < below]
        small = [index for index in usable if self.coins[index]['value'] <= UNIT]
        for index in small or usable:
            count = self._take(index, amount)
            self.held[index] += count
            amount -= count * self.coins[index]['value']
        if amount:
            raise MapError('This amount cannot be paid exactly with the coins of this sheet.')

    def _store(self):
        for coin, held, rest in zip(self.coins, self.held, self.rest, strict=True):
            old = _read(self.data, coin['path'])
            if _number(old) != held + rest:
                _write(self.data, coin['path'], _plain(held + rest, old))


def _slot(template, name, path=()):
    """Where the owned-item template puts one of its values."""
    if template == name:
        return path
    if isinstance(template, dict):
        for key, value in template.items():
            found = _slot(value, name, (*path, key))
            if found is not None:
                return found
    return None


def _at(entry, template, name):
    path = _slot(template, name)
    for key in path or ():
        entry = entry.get(key) if isinstance(entry, dict) else None
    return entry if path else None


def _filled(template, values):
    if isinstance(template, dict):
        return {key: _filled(value, values) for key, value in template.items()}
    if isinstance(template, list):
        return [_filled(value, values) for value in template]
    return deepcopy(values[template]) if isinstance(template, str) and template in values else template


def _lists(rule, data):
    """Every list of owned items that exists in the sheet, with the types kept there."""
    kept = {}
    for row in rule['items']:
        kept.setdefault(row['path'], set()).update(row.get('types') or ['*'])
    for path, types in kept.items():
        rows = _read(data, path)
        if isinstance(rows, list):
            yield rows, types


def owned(rule, data):
    """Items of the sheet that can be sold, counted in whole lots."""
    template, seen = rule['entry'], set()
    for rows, types in _lists(rule, data):
        for row in rows:
            key, name = _at(row, template, '$id'), _at(row, template, '$name')
            kind = _at(row, template, '$type')
            if (not isinstance(key, str) or not key or key in seen or not isinstance(name, str) or not name.strip()
                    or not isinstance(kind, str) or not {kind, '*'} & types):
                continue
            document = _at(row, template, '$data')
            document = document if isinstance(document, dict) else {}
            pieces = _number(_at(row, template, '$quantity')) if _slot(template, '$quantity') else Fraction(1)
            size = lot(rule, document)
            seen.add(key)
            yield {'id': key, 'name': name.strip()[:120], 'type': kind[:80], 'data': document, 'lot': size,
                   'quantity': max(0, math.floor((pieces or 0) / size)), 'rows': rows, 'row': row}


def give(rule, data, entry, count):
    """Put a bought item in the sheet, joining an identical one that is already there."""
    path = next((row['path'] for row in rule['items']
                 if not row.get('types') or entry.type in row['types']), None)
    if path is None:
        raise MapError(_UNFIT)
    rows = _read(data, path)
    if rows is None:
        rows = []
        _write(data, path, rows)
    if not isinstance(rows, list):
        raise MapError(_UNFIT)
    template, pieces = rule['entry'], count * lot(rule, entry.data)
    slot = _slot(template, '$quantity')
    values = {'$id': None, '$source': str(entry.item_id or entry.pk), '$name': entry.name, '$type': entry.type,
              '$data': entry.data, '$quantity': None}

    def shape(row):
        return json.dumps(_blank(row, template), sort_keys=True)
    wanted = shape(_filled(template, values))
    for row in rows if slot else ():
        number = _number(_at(row, template, '$quantity')) if isinstance(row, dict) else None
        if number and number > 0 and shape(row) == wanted:
            _set(row, slot, _plain(number + pieces, _at(row, template, '$quantity')))
            return
    for _ in range(1 if slot else pieces):
        rows.append(_filled(template, {**values, '$id': str(uuid4()), '$quantity': pieces}))


def _blank(row, template):
    """The row without what makes two identical items differ."""
    result = deepcopy(row)
    for name in ('$id', '$quantity', '$source'):
        slot = _slot(template, name)
        if slot:
            _set(result, slot, None)
    return result


def _set(row, path, value):
    for key in path[:-1]:
        row = row.get(key) if isinstance(row, dict) else None
    if isinstance(row, dict):
        row[path[-1]] = value


def take(rule, item, count):
    """Remove sold lots from the sheet; the item leaves the list with its last piece."""
    template, row = rule['entry'], item['row']
    slot = _slot(template, '$quantity')
    left = (_number(_at(row, template, '$quantity')) or 0) - count * item['lot'] if slot else 0
    if left > 0:
        _set(row, slot, _plain(left, _at(row, template, '$quantity')))
    else:
        item['rows'][:] = [other for other in item['rows'] if other is not row]
