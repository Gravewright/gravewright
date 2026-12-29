"""Merchants and chests: what each member may see of a stock, the GM's changes and the trades.

Raw membership-based helpers are called only inside table.domain, which owns the
transaction, the receipt and the notification. Command results carry identifiers
only, so a repeated receipt never shows a stock to someone who lost access to it.
"""

from collections import defaultdict
from copy import deepcopy
from uuid import uuid4

from gravewright.campaigns.read_scope import reuse
from gravewright.campaigns.variants import resolve as variant_policy
from gravewright.maps.objects import boolean
from gravewright.maps.services import MapError, title
from gravewright.table.domain import document, identifier, version

from . import pins, sheets, wares
from .models import LOOTED, Stock, StockEntry

MAX_STOCKS = 200
MAX_ENTRIES = 300
MAX_BATCH = 100
MAX_MONEY = 10 ** 14  # hundredths: exact in every browser
MAX_QUANTITY = 1_000_000
MAX_RATE = 200
FIELDS = {'name', 'description', 'assetId', 'money', 'currency', 'open'}
OWN_FIELDS = {'merchant': {'rate'}, 'chest': {'shown', 'actorId'}, 'drops': {'shown', 'actorId'}, 'loot': {'shown'}}
_INVALID = 'Invalid merchant or chest.'
_NOT_FOUND = 'Merchant or chest not found.'


def _keys(payload, allowed, required=()):
    # The table adds the current scene to every command; stocks belong to the campaign.
    if set(payload) - set(allowed) - {'sceneId', 'mapId'} or set(required) - set(payload):
        raise MapError(_INVALID)


def _integer(value, high, error=_INVALID):
    if type(value) is not int or not 0 <= value <= high:
        raise MapError(error)
    return value


def _text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise MapError(_INVALID)
    return value.strip()


def amount(value):
    return _integer(value, MAX_MONEY, 'Invalid amount.')


def quantity(value):
    return None if value is None else _integer(value, MAX_QUANTITY, 'Invalid quantity.')


def _gm(who):
    if who.role != 'gm':
        raise MapError('Only the GM can change merchants and chests.', 'forbidden')


def _entries(who, stocks):
    """Entries of these stocks that exist in the table's selected edition, without their documents."""
    rows = StockEntry.objects.filter(stock__in=stocks)
    if who.role != 'gm':
        rows = rows.filter(hidden=False)
    policy = variant_policy(who.campaign)
    if policy:
        rows = policy.filter_queryset(rows)
    return rows.defer('data')


def project_entry(row, who, readable):
    result = {'id': str(row.pk), 'name': row.name, 'type': row.type, 'price': row.price, 'quantity': row.quantity,
              'itemId': str(row.item_id) if row.item_id in readable else None}
    if who.role == 'gm':
        result.update(hidden=row.hidden, version=row.version)
    return result


def project(row, who, entries, readable, rule):
    """A player receives an open stock and what is on display, and nothing about the rest."""
    result = {'id': str(row.pk), 'kind': row.kind, 'name': row.name,
              'image': f'/game/map-assets/{row.image_id}' if row.image_id else None}
    if row.kind != 'merchant':
        result['open'] = row.open
        if who.role != 'gm' and not row.open:
            return result
        result['split'] = share(who, row, rule) if row.kind in LOOTED else None
    else:
        result['rate'] = row.rate
    result.update(description=row.description, money=row.money, currency=row.currency,
                  entries=[project_entry(entry, who, readable) for entry in entries])
    if row.kind in LOOTED and who.role != 'gm':
        for entry in result['entries']:
            del entry['price']  # What it is worth is for the characters to find out.
    if who.role == 'gm':
        result.update(open=row.open, shown=row.shown, assetId=str(row.image_id) if row.image_id else None, version=row.version)
        if row.kind == 'drops':
            result['actorId'] = str(row.actor_id) if row.actor_id else None
        if row.kind == 'loot':
            result['tokenId'] = str(row.token_id)
    return result


def _readable(who, entries):
    """Campaign items this member may open from the shop."""
    from gravewright.items.models import Item
    from gravewright.items.services import access
    ids = {row.item_id for row in entries if row.item_id}
    if not ids:
        return set()
    return {row.pk for row in Item.objects.filter(campaign_id=who.campaign_id, pk__in=ids) if access(row, who)}


def state(who, scene_id=None):
    from gravewright.items.services import types
    # A loot is out of play while its creature is not marked as dead.
    rows = Stock.objects.filter(campaign_id=who.campaign_id).exclude(kind='loot', token__death_marker__isnull=True)
    if who.role != 'gm':
        away = pins.out_of_reach(who)
        rows = [row for row in rows if row.visible and str(row.pk) not in away]
    rows = list(rows)
    if not rows:
        return {'stocks': [], 'types': [], 'sheets': None, 'isGM': who.role == 'gm'}
    rule = sheets.rules(who.campaign)
    entries = list(_entries(who, [row for row in rows if who.role == 'gm' or row.open]))
    found = types(who.campaign.system, campaign_id=who.campaign_id)
    if who.role == 'gm':
        sold = wares.sold_types(rule, found)
        found = [{**kind, 'sold': sold is None or kind['id'] in sold} for kind in found]
    readable, by_stock = _readable(who, entries), defaultdict(list)
    for entry in entries:
        by_stock[entry.stock_id].append(entry)
    return {'stocks': [project(row, who, by_stock[row.pk], readable, rule) for row in rows],
            'types': found,
            # Without this the system keeps its own sheets and members settle them by hand.
            'sheets': {'actorTypes': rule.get('actorTypes')} if rule else None, 'isGM': who.role == 'gm'}


def shows_asset(member, asset_id):
    """Whether a merchant or chest shows this image to the campaign's members."""
    found = {str(row.pk) for row in Stock.objects.filter(campaign_id=member.campaign_id, image_id=asset_id) if row.visible}
    return bool(found and found - pins.out_of_reach(member))


def get(value, who):
    row = Stock.objects.filter(pk=identifier(value), campaign_id=who.campaign_id).first()
    if row is None or who.role != 'gm' and not (row.visible and str(row.pk) not in pins.out_of_reach(who)):
        raise MapError(_NOT_FOUND, 'not_found')
    return row


def _image(value, who):
    if value is None:
        return None
    from gravewright.maps.models import MapAsset
    row = MapAsset.objects.filter(pk=identifier(value), campaign_id=who.campaign_id,
                                  generated_for__isnull=True).first()
    if row is None:
        raise MapError('Image not found.', 'not_found')
    return row


def clean(payload):
    """Validate the authored fields that are present; also applied to imported archives."""
    result = {}
    if 'name' in payload:
        result['name'] = title(payload['name'])
    if 'description' in payload:
        result['description'] = _text(payload['description'], 4000)
    if 'money' in payload:
        result['money'] = amount(payload['money'])
    if 'currency' in payload:
        result['currency'] = _text(payload['currency'], 12)
    if 'rate' in payload:
        result['rate'] = _integer(payload['rate'], MAX_RATE)
    for key in ('open', 'shown'):
        if key in payload:
            result[key] = boolean(payload[key])
    return result


def _assign(row, payload, who):
    for key, value in clean(payload).items():
        setattr(row, key, value)
    if 'assetId' in payload:
        row.image = _image(payload['assetId'], who)
    if 'actorId' in payload:
        _link(row, payload, who)


def _link(row, payload, who):
    """Turn a chest into the drops of a sheet, or back into a chest that starts closed."""
    from gravewright.actors.services import get as actor
    if payload['actorId'] is None:
        if row.kind == 'drops':
            row.kind, row.actor, row.open, row.shown = 'chest', None, False, False
        return
    sheet = actor(payload['actorId'], who)
    if Stock.objects.filter(actor=sheet).exclude(pk=row.pk).exists():
        raise MapError('This sheet already has drops.', 'conflict')
    if row.kind == 'chest':
        # Loot is there to be taken, unless the GM asks for a closed one.
        row.kind, row.open = 'drops', boolean(payload.get('open', True))
    row.actor = sheet


def _documents(who, sources, rule):
    """Resolve campaign items, compendium entries and written ones, in the order they were given."""
    from gravewright.compendiums import services as compendiums
    from gravewright.compendiums.catalog import KINDS, available
    from gravewright.items.services import get as item, types
    if not isinstance(sources, list) or not 1 <= len(sources) <= MAX_BATCH:
        raise MapError(_INVALID)
    packs = defaultdict(list)
    for source in sources:
        if not isinstance(source, dict) or set(source) not in ({'itemId'}, {'packId', 'id'}, {'name'}, {'name', 'type'}):
            raise MapError(_INVALID)
        if 'packId' in source:
            if not isinstance(source['packId'], str) or not isinstance(source['id'], str):
                raise MapError(_INVALID)
            if source['id'] not in packs[source['packId']]:
                packs[source['packId']].append(source['id'])
    found = {}
    for pack, ids in packs.items():
        native = pack.startswith('native:')
        record = next(iter(available(who, pack)), None) if native else None
        if native and (record is None or KINDS[record[3]['type']] != 'item'):
            raise MapError('Only items can be sold.')
        for entry in compendiums.command(who, 'read', {'packId': pack, 'ids': ids})['entries']:
            if not native and entry['kind'] != 'item':
                raise MapError('Only items can be sold.')
            found[pack, str(entry['id'])] = entry if native else {**entry['data'], 'name': entry['name']}
    result = []
    for source in sources:
        if 'itemId' in source:
            row = item(source['itemId'], who)
            result.append({'item': row, 'name': row.name, 'type': row.type, 'data': row.data})
        elif 'name' in source:
            result.append({'item': None, 'name': title(source['name']), **_written(who, source.get('type', ''))})
        else:
            entry = found.get((source['packId'], source['id']))
            if entry is None:
                raise MapError('Entry not found.', 'not_found')
            result.append({'item': None, 'name': title(entry.get('name')), 'type': title(entry.get('type'), 80),
                           'data': {key: value for key, value in document(entry.get('data', {})).items()
                                    if key != 'importFolder'}})
    sold = wares.sold_types(rule, types(who.campaign.system, campaign_id=who.campaign_id))
    if sold is not None and any(source['type'] not in sold for source in result):
        raise MapError('This item does not fit this sheet.')
    return result


def _written(who, kind):
    """An item that exists only here. It needs a type only when the system has them."""
    from gravewright.items.services import types
    known = {row['id'] for row in types(who.campaign.system, campaign_id=who.campaign_id)}
    if (kind or known) and kind not in known:
        raise MapError(_INVALID)
    policy = variant_policy(who.campaign) if known else None
    return {'type': kind, 'data': policy.prepare({}, None, create=True) if policy else {}}


def _entry(stock, value):
    row = stock.entries.filter(pk=identifier(value)).first()
    if row is None:
        raise MapError('This item is no longer here.', 'not_found')
    return row


def _shop(value, who, kinds=('merchant',)):
    stock = get(value, who)
    if stock.kind not in kinds or who.role != 'gm' and not stock.open:
        raise MapError(_NOT_FOUND, 'not_found')
    return stock


def _count(value):
    if type(value) is not int or not 1 <= value <= MAX_QUANTITY:
        raise MapError('Invalid quantity.')
    return value


def _trader(who, value, rule):
    """The character that trades. Without rules for its sheet it only signs the chat record."""
    from gravewright.actors.services import get as actor
    if value is None and rule is None:
        return None
    row = actor(value, who, True)
    if rule and not sheets.trades(rule, row):
        raise MapError('This character cannot trade.')
    return row


def _save_sheet(who, row, data, owner=None):
    """Write a sheet as someone who controls it, which for a share is not who divided it."""
    from gravewright.actors.services import save_sheet
    from gravewright.realtime.dispatch import changed
    result = save_sheet(owner or who, {'actorId': str(row.pk), 'version': row.version, 'sheetVersion': row.sheet_version,
                              'name': row.name, 'data': data})
    changed(who.campaign_id, who.user_id, 'actors', 'sheet.save', uuid4(), result, about={'actors': [row.pk]})


_TEXTS = {
    'buy': '{trader} bought {count} × {item} from {stock}: {total}',
    'sell': '{trader} sold {count} × {item} to {stock}: {total}',
    'take': '{trader} took {count} × {item} from {stock}',
    'take-money': '{trader} took {total} from {stock}',
    'split': '{trader} split the money in {stock} among {count}: {total} each',
}


def _record(who, stock, actor, action, name='', count=1, total=0, public=False):
    """Write the trade in the chat. What a GM trades in private stays with the GMs."""
    from gravewright.campaigns.models import Membership
    from gravewright.chat.models import Message, Recipient
    from gravewright.realtime.dispatch import message as publish
    trader = actor.name if actor else who.user.name
    value = f'{total // 100:,}' + (f'.{total % 100:02}'.rstrip('0') if total % 100 else '')
    value = f'{value} {stock.currency}'.strip()
    row = Message.objects.create(
        campaign_id=who.campaign_id, author_id=who.user_id, author_name=who.user.name, request_id=uuid4(),
        visibility='gm' if who.role == 'gm' and not public else 'public',
        text=_TEXTS[action].format(trader=trader, count=count, item=name, stock=stock.name or 'the loot', total=value),
        metadata={'trade': {'action': action, 'trader': trader, 'merchant': stock.name, 'item': name,
                            'quantity': count, 'total': value}})
    if row.visibility == 'gm':
        Recipient.objects.bulk_create([Recipient(message=row, user_id=pk) for pk in Membership.objects.filter(
            campaign_id=who.campaign_id, role='gm').values_list('user_id', flat=True)])
    publish(who.campaign_id, row.pk)


def _agreed(payload, value):
    """A trade happens only at the price the member saw."""
    if amount(payload.get('price')) != value:
        raise MapError('The price changed.', 'conflict')


def _buy(who, payload):
    _keys(payload, {'id', 'entryId', 'actorId', 'quantity', 'price'}, {'id', 'entryId', 'quantity', 'price'})
    stock, count, rule = _shop(payload['id'], who), _count(payload['quantity']), sheets.rules(who.campaign)
    entry = _entries(who, [stock]).filter(pk=identifier(payload['entryId'])).first()
    if entry is None:
        raise MapError('This item is no longer here.', 'not_found')
    _agreed(payload, entry.price)
    if entry.quantity is not None and entry.quantity < count:
        raise MapError('There are not enough left.', 'conflict')
    total = entry.price * count
    if stock.money + total > MAX_MONEY:
        raise MapError('Invalid amount.')
    actor = _trader(who, payload.get('actorId'), rule)
    if rule:
        if entry.system_id != who.campaign.system:
            raise MapError('This item does not fit this sheet.')
        data = deepcopy(actor.data)
        sheets.Purse(rule, data).pay(total)
        sheets.give(rule, data, entry, count)
        _save_sheet(who, actor, data)
    if entry.quantity is not None:
        entry.quantity -= count
        entry.version += 1
        entry.save(update_fields=['quantity', 'version'])
    _pay(stock, total)
    _record(who, stock, actor, 'buy', entry.name, count, total)
    return {'id': str(stock.pk), 'entryId': str(entry.pk), 'quantity': count, 'total': total}


def _pay(stock, total):
    stock.money += total
    stock.version += 1
    stock.save(update_fields=['money', 'version', 'updated_at'])


def _offer(stock, price, count, step=1):
    """What the merchant pays, rounded down to what the coins can express."""
    total = price * count * stock.rate // 100
    return total - total % step


def _goods(who, stock, rule, data):
    """What this character can sell here. The price on display wins over the sheet's own."""
    policy, shown = variant_policy(who.campaign), {}
    for entry in _entries(who, [stock]).filter(hidden=False).defer(None):
        shown.setdefault((entry.name, entry.type), []).append(entry)
    for item in sheets.owned(rule, data):
        if policy and not policy.matches(item['data']):
            continue
        item['entry'] = next((entry for entry in shown.get((item['name'], item['type']), ())
                              if entry.data == item['data']), None)
        item['price'] = item['entry'].price if item['entry'] else sheets.price(rule, item['data'])
        yield item


def _restock(who, stock, entry, count, **source):
    """Put sold items on display, together with an identical entry when there is one."""
    if entry is None:
        if stock.entries.count() >= MAX_ENTRIES:
            raise MapError(f'There is room for at most {MAX_ENTRIES} items.')
        return StockEntry.objects.create(stock=stock, system_id=who.campaign.system, quantity=count, **source)
    if entry.quantity is not None:
        entry.quantity = quantity(entry.quantity + count)
        entry.version += 1
        entry.save(update_fields=['quantity', 'version'])
    return entry


def _sell(who, payload):
    rule = sheets.rules(who.campaign)
    named = {'actorId', 'itemId'} if rule else {'name'}
    _keys(payload, {'id', 'actorId', 'quantity', 'price'} | named, {'id', 'quantity', 'price'} | named)
    stock, count = _shop(payload['id'], who), _count(payload['quantity'])
    if not stock.rate:
        raise MapError('This merchant does not buy items.')
    actor = _trader(who, payload.get('actorId'), rule)
    if rule:
        data = deepcopy(actor.data)
        item = next((row for row in _goods(who, stock, rule, data) if row['id'] == payload['itemId']), None)
        if item is None:
            raise MapError('This item is no longer in the sheet.', 'not_found')
        if item['price'] is None:
            raise MapError('This item has no price.')
        _agreed(payload, item['price'])
        if item['quantity'] < count:
            raise MapError('There are not enough left.', 'conflict')
        purse = sheets.Purse(rule, data)
        source, entry, step = {key: item[key] for key in ('name', 'type', 'data', 'price')}, item['entry'], sheets.step(rule)
        document(item['data'])
    else:
        name = title(payload['name'])
        entry = next((row for row in _entries(who, [stock]).filter(hidden=False)
                      if row.name.casefold() == name.casefold()), None)
        if entry:
            _agreed(payload, entry.price)
        source, step = {'name': entry.name if entry else name, 'type': '', 'price': amount(payload['price'])}, 1
    total = _offer(stock, source['price'], count, step)
    if total > stock.money:
        raise MapError('The merchant does not have enough money.')
    if rule:
        sheets.take(rule, item, count)
        purse.receive(total)
        _save_sheet(who, actor, data)
    entry = _restock(who, stock, entry, count, **source)
    _pay(stock, -total)
    _record(who, stock, actor, 'sell', source['name'], count, total)
    return {'id': str(stock.pk), 'entryId': str(entry.pk), 'quantity': count, 'total': total}


def goods(who, stock_id, actor_id):
    """The money of a character the member controls and what this merchant would pay for its items.

    Without a character, what the GM can put in this stock.
    """
    from gravewright.actors.services import get as actor
    if actor_id is None:
        _gm(who)
        stock, rule = get(stock_id, who), sheets.rules(who.campaign)
        return {'id': str(stock.pk), 'items': wares.listing(who, rule)}
    stock, rule = _shop(stock_id, who), sheets.rules(who.campaign)
    if rule is None:
        raise MapError('This system does not trade with its sheets.', 'unavailable')
    row = actor(actor_id, who, True)
    if not sheets.trades(rule, row):
        raise MapError('This character cannot trade.')
    purse = sheets.Purse(rule, deepcopy(row.data))
    return {'id': str(stock.pk), 'actorId': str(row.pk), 'money': purse.total, 'step': sheets.step(rule),
            'items': [{key: item[key] for key in ('id', 'name', 'type', 'quantity', 'lot', 'price')}
                      for item in _goods(who, stock, rule, row.data)]}


def _take(who, payload):
    _keys(payload, {'id', 'entryId', 'actorId', 'quantity'}, {'id', 'entryId', 'quantity'})
    chest, count, rule = _shop(payload['id'], who, LOOTED), _count(payload['quantity']), sheets.rules(who.campaign)
    entry = _entries(who, [chest]).filter(pk=identifier(payload['entryId'])).first()
    if entry is None:
        raise MapError('This item is no longer here.', 'not_found')
    if entry.quantity is None or entry.quantity < count:
        raise MapError('There are not enough left.', 'conflict')
    actor = _trader(who, payload.get('actorId'), rule)
    if rule:
        if entry.system_id != who.campaign.system:
            raise MapError('This item does not fit this sheet.')
        data = deepcopy(actor.data)
        sheets.give(rule, data, entry, count)
        _save_sheet(who, actor, data)
    result = {'id': str(chest.pk), 'entryId': str(entry.pk), 'quantity': count, **_board(chest)}
    if entry.quantity == count:
        entry.delete()
    else:
        entry.quantity -= count
        entry.version += 1
        entry.save(update_fields=['quantity', 'version'])
    _record(who, chest, actor, 'take', entry.name, count)
    return result


def _take_money(who, payload):
    _keys(payload, {'id', 'actorId', 'amount'}, {'id', 'amount'})
    chest, rule, total = _shop(payload['id'], who, LOOTED), sheets.rules(who.campaign), amount(payload['amount'])
    if not total:
        raise MapError('Invalid amount.')
    if total > chest.money:
        raise MapError('There is not enough money left.', 'conflict')
    actor = _trader(who, payload.get('actorId'), rule)
    if rule:
        data = deepcopy(actor.data)
        sheets.Purse(rule, data).receive(total)
        _save_sheet(who, actor, data)
    _pay(chest, -total)
    _record(who, chest, actor, 'take-money', total=total)
    return {'id': str(chest.pk), 'total': total, **_board(chest)}


def party(who, rule):
    """One character for each player who shares the loot, with the membership that controls it.

    Characters with a token on the map where the members are share it; when none has one,
    every player's character does, or every player when the sheets have no rules.
    """
    from gravewright.actors.models import Actor
    from gravewright.campaigns.models import Membership
    from gravewright.maps.audience import destination
    from gravewright.tokens.models import Token
    players = list(Membership.objects.select_related('user', 'campaign').filter(
        campaign_id=who.campaign_id, role='player', user__is_active=True).order_by('pk'))
    policy, actors = variant_policy(who.campaign), Actor.objects.filter(campaign_id=who.campaign_id)
    if policy:
        actors = policy.filter_queryset(actors)
    owned = [(row, {key for key, level in row.permissions.items() if level == 'owner'})
             for row in actors.defer('data').order_by('created_at', 'pk') if not rule or sheets.trades(rule, row)]
    scene = destination(who)
    present = set(Token.objects.filter(scene=scene).values_list('actor_id', flat=True)) if scene else set()
    found, near = {}, {}
    for player in players:
        own = [row for row, owners in owned if str(player.user_id) in owners]
        for row in [row for row in own if row.pk in present][:1]:
            near.setdefault(row.pk, (row, player))
        for row in own[:1]:
            found.setdefault(row.pk, (row, player))
    if near or rule:
        return list((near or found).values())
    return [(None, player) for player in players]


def share(who, chest, rule, members=None):
    """How the money divides equally; what is left over stays in the chest."""
    if not chest.money:
        return None
    count = len(members if members is not None else reuse(('party', who.pk), lambda: party(who, rule)))
    if not count:
        return None
    each, step = chest.money // count, sheets.step(rule) if rule else 1
    each -= each % step
    return {'count': count, 'each': each} if each else None


def _split(who, payload):
    _keys(payload, {'id', 'count', 'each'}, {'id', 'count', 'each'})
    chest, rule = _shop(payload['id'], who, LOOTED), sheets.rules(who.campaign)
    members = party(who, rule)
    shared = share(who, chest, rule, members)
    if shared is None:
        raise MapError('There is not enough money to split.')
    if shared != {'count': payload['count'], 'each': payload['each']}:
        raise MapError('The shares changed.', 'conflict')
    for actor, player in members if rule else ():
        data = deepcopy(actor.data)
        sheets.Purse(rule, data).receive(shared['each'])
        _save_sheet(who, actor, data, player)
    total = shared['each'] * shared['count']
    _pay(chest, -total)
    _record(who, chest, None, 'split', count=shared['count'], total=shared['each'], public=chest.open)
    return {'id': str(chest.pk), 'total': total, **shared, **_board(chest)}


def _board(stock):
    """Tell the boards too when the stock stands on a map or belongs to a dead creature."""
    if stock.kind == 'loot':
        return {'loot': True}
    return {'board': True} if str(stock.pk) in pins.placed(stock.campaign_id) else {}


def _look(stock):
    """A chest or a dead creature on a map shows whether something is left in it."""
    return _board(stock) if stock.kind in LOOTED else {}


def _stored(stock, value):
    """A chest holds a number of things; only a merchant may never run out."""
    if stock.kind != 'merchant' and not value:
        raise MapError('Invalid quantity.')
    return quantity(value)


def command(who, action, payload):
    """Apply one already serialized domain command, without bypassing its receipt."""
    member = {'buy': _buy, 'sell': _sell, 'take': _take, 'take-money': _take_money, 'split': _split}.get(action)
    if member:
        return member(who, payload)
    _gm(who)
    if action == 'create':
        kind = payload.get('kind', 'merchant')
        if kind not in ('merchant', 'chest'):
            raise MapError(_INVALID)
        _keys(payload, FIELDS | OWN_FIELDS[kind] | {'kind'}, {'name'})
        if Stock.objects.filter(campaign_id=who.campaign_id).exclude(kind='loot').count() >= MAX_STOCKS:
            raise MapError(f'A campaign can have at most {MAX_STOCKS} merchants and chests.')
        row = Stock(campaign_id=who.campaign_id, kind=kind, currency=(sheets.rules(who.campaign) or {}).get('currency', ''))
        _assign(row, payload, who)
        row.save()
        return {'id': str(row.pk), 'version': row.version}
    if action not in ('update', 'delete', 'entry-add', 'entry-update', 'entry-remove'):
        raise MapError('Unknown command.')
    allowed = {'update': FIELDS | {'rate', 'shown', 'actorId', 'version'}, 'delete': {'version'},
               'entry-add': {'sources', 'price', 'quantity', 'hidden'},
               'entry-update': {'entryId', 'version', 'price', 'quantity', 'hidden'},
               'entry-remove': {'entryId', 'version'}}[action] | {'id'}
    _keys(payload, allowed, {'id'})
    row = get(payload['id'], who)
    if action == 'update':
        _keys(payload, FIELDS | OWN_FIELDS[row.kind] | {'id', 'version'})
        version(row, payload)
        _assign(row, payload, who)
        placed = _board(row)
        if row.kind == 'drops':
            pins.rows(who.campaign_id).filter(data__stockId=str(row.pk)).delete()
        row.version += 1
        row.save()
        return {'id': str(row.pk), 'version': row.version, **placed}
    if action == 'delete':
        version(row, payload)
        result = {'id': str(row.pk), **_board(row)}
        pins.rows(who.campaign_id).filter(data__stockId=str(row.pk)).delete()
        row.delete()
        return result
    if action == 'entry-add':
        rule = sheets.rules(who.campaign)
        found = _documents(who, payload.get('sources'), rule)
        if row.entries.count() + len(found) > MAX_ENTRIES:
            raise MapError(f'There is room for at most {MAX_ENTRIES} items.')
        prices = [amount(payload['price']) if 'price' in payload else wares.price(rule, source['data']) or 0
                  for source in found]
        values = {'quantity': _stored(row, payload.get('quantity', None if row.kind == 'merchant' else 1)),
                  'hidden': boolean(payload.get('hidden', False))}
        created = [StockEntry.objects.create(stock=row, system_id=who.campaign.system, price=price, **values, **source)
                   for source, price in zip(found, prices, strict=True)]
        return {'id': str(row.pk), 'entryIds': [str(entry.pk) for entry in created], **_look(row)}
    entry = _entry(row, payload.get('entryId'))
    version(entry, payload)
    if action == 'entry-remove':
        entry.delete()
        return {'id': str(row.pk), **_look(row)}
    if 'price' in payload:
        entry.price = amount(payload['price'])
    if 'quantity' in payload:
        entry.quantity = _stored(row, payload['quantity'])
    if 'hidden' in payload:
        entry.hidden = boolean(payload['hidden'])
    entry.version += 1
    entry.save(update_fields=['price', 'quantity', 'hidden', 'version'])
    return {'id': str(row.pk), 'entryId': str(entry.pk), 'version': entry.version, **_look(row)}


def validate_record(record):
    """Apply the limits above to one untrusted archive record."""
    fields = record['fields']
    if record['model'] == 'gravewright_maps.sceneobject':
        pins.validate_archived(fields.get('data') or {})
        return
    if type(fields.get('version')) is not int or not 1 <= fields['version'] < 2 ** 31:
        raise MapError(_INVALID)
    if record['model'] == 'gravewright_trade.stock':
        names = ('name', 'description', 'money', 'currency', 'rate', 'open', 'shown')
        kind = fields.get('kind')
        if (kind not in OWN_FIELDS or set(names) - set(fields) or fields.get('actor') is not None and kind != 'drops'
                or (fields.get('token') is not None) != (kind == 'loot')):
            raise MapError(_INVALID)
        # The loot of a creature whose name is masked has no name either.
        clean({name: fields[name] for name in names if not (name == 'name' and kind == 'loot' and fields[name] == '')})
        return
    title(fields.get('name'))
    _text(fields.get('type'), 80)  # Empty for an item sold by name.
    document(fields.get('data'))
    amount(fields.get('price'))
    quantity(fields.get('quantity'))
    boolean(fields.get('hidden'))


def public_state(campaign_id, user_id, scene_id=None):
    """Authorized extension entry point; raw membership-based helpers stay internal."""
    from gravewright.table.domain import state as read
    return read(campaign_id, user_id, 'trade', scene_id)


def public_goods(campaign_id, user_id, stock_id, actor_id):
    """Recheck live membership and access to both the merchant and the sheet."""
    from gravewright.journals.services import member
    return goods(member(campaign_id, user_id), stock_id, actor_id)


def public_command(campaign_id, user_id, action, data, request_id):
    """Use the shared transaction, permission and idempotency boundary."""
    from gravewright.table.domain import command as execute
    return execute(campaign_id, user_id, 'trade', action, data, request_id)
