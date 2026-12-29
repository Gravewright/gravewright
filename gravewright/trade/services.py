"""Merchants: what each member may see of a stock, and the GM's changes to it.

Raw membership-based helpers are called only inside table.domain, which owns the
transaction, the receipt and the notification. Command results carry identifiers
only, so a repeated receipt never shows a stock to someone who lost access to it.
"""

from collections import defaultdict

from gravewright.campaigns.variants import resolve as variant_policy
from gravewright.maps.objects import boolean
from gravewright.maps.services import MapError, title
from gravewright.table.domain import document, identifier, version

from .models import Stock, StockEntry

MAX_STOCKS = 200
MAX_ENTRIES = 300
MAX_BATCH = 100
MAX_MONEY = 10 ** 14  # hundredths: exact in every browser
MAX_QUANTITY = 1_000_000
MAX_RATE = 200
FIELDS = {'name', 'description', 'assetId', 'money', 'currency', 'rate', 'open'}
_INVALID = 'Invalid merchant.'
_NOT_FOUND = 'Merchant not found.'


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
        raise MapError('Only the GM can change merchants.', 'forbidden')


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


def project(row, who, entries, readable):
    """A player receives an open merchant and what is on display, and nothing about the rest."""
    result = {
        'id': str(row.pk), 'kind': row.kind, 'name': row.name, 'description': row.description,
        'image': f'/game/map-assets/{row.image_id}' if row.image_id else None,
        'money': row.money, 'currency': row.currency, 'rate': row.rate,
        'entries': [project_entry(entry, who, readable) for entry in entries],
    }
    if who.role == 'gm':
        result.update(open=row.open, assetId=str(row.image_id) if row.image_id else None, version=row.version)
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
    rows = Stock.objects.filter(campaign_id=who.campaign_id)
    if who.role != 'gm':
        rows = rows.filter(open=True)
    rows = list(rows)
    if not rows:
        return {'stocks': [], 'types': [], 'isGM': who.role == 'gm'}
    entries = list(_entries(who, rows))
    readable, by_stock = _readable(who, entries), defaultdict(list)
    for entry in entries:
        by_stock[entry.stock_id].append(entry)
    return {'stocks': [project(row, who, by_stock[row.pk], readable) for row in rows],
            'types': types(who.campaign.system, campaign_id=who.campaign_id), 'isGM': who.role == 'gm'}


def shows_asset(member, asset_id):
    """Whether an open merchant shows this image to the campaign's members."""
    return Stock.objects.filter(campaign_id=member.campaign_id, open=True, image_id=asset_id).exists()


def get(value, who):
    row = Stock.objects.filter(pk=identifier(value), campaign_id=who.campaign_id).first()
    if row is None or (who.role != 'gm' and not row.open):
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
    if 'open' in payload:
        result['open'] = boolean(payload['open'])
    return result


def _assign(row, payload, who):
    for key, value in clean(payload).items():
        setattr(row, key, value)
    if 'assetId' in payload:
        row.image = _image(payload['assetId'], who)


def _documents(who, sources):
    """Resolve campaign items and compendium entries, in the order they were given."""
    from gravewright.compendiums import services as compendiums
    from gravewright.compendiums.catalog import KINDS, available
    from gravewright.items.services import get as item
    if not isinstance(sources, list) or not 1 <= len(sources) <= MAX_BATCH:
        raise MapError(_INVALID)
    packs = defaultdict(list)
    for source in sources:
        if not isinstance(source, dict) or set(source) not in ({'itemId'}, {'packId', 'id'}):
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
        else:
            entry = found.get((source['packId'], source['id']))
            if entry is None:
                raise MapError('Entry not found.', 'not_found')
            result.append({'item': None, 'name': title(entry.get('name')), 'type': title(entry.get('type'), 80),
                           'data': {key: value for key, value in document(entry.get('data', {})).items()
                                    if key != 'importFolder'}})
    return result


def _entry(stock, value):
    row = stock.entries.filter(pk=identifier(value)).first()
    if row is None:
        raise MapError('This item is no longer here.', 'not_found')
    return row


def command(who, action, payload):
    """Apply one already serialized domain command, without bypassing its receipt."""
    _gm(who)
    if action == 'create':
        _keys(payload, FIELDS, {'name'})
        if Stock.objects.filter(campaign_id=who.campaign_id).count() >= MAX_STOCKS:
            raise MapError(f'A campaign can have at most {MAX_STOCKS} merchants.')
        row = Stock(campaign_id=who.campaign_id)
        _assign(row, payload, who)
        row.save()
        return {'id': str(row.pk), 'version': row.version}
    if action not in ('update', 'delete', 'entry-add', 'entry-update', 'entry-remove'):
        raise MapError('Unknown merchant command.')
    allowed = {'update': FIELDS | {'version'}, 'delete': {'version'},
               'entry-add': {'sources', 'price', 'quantity', 'hidden'},
               'entry-update': {'entryId', 'version', 'price', 'quantity', 'hidden'},
               'entry-remove': {'entryId', 'version'}}[action] | {'id'}
    _keys(payload, allowed, {'id'})
    row = get(payload['id'], who)
    if action == 'update':
        version(row, payload)
        _assign(row, payload, who)
        row.version += 1
        row.save()
        return {'id': str(row.pk), 'version': row.version}
    if action == 'delete':
        version(row, payload)
        row.delete()
        return {'id': payload['id']}
    if action == 'entry-add':
        found = _documents(who, payload.get('sources'))
        if row.entries.count() + len(found) > MAX_ENTRIES:
            raise MapError(f'A merchant can have at most {MAX_ENTRIES} items.')
        values = {'price': amount(payload.get('price', 0)), 'quantity': quantity(payload.get('quantity')),
                  'hidden': boolean(payload.get('hidden', False))}
        created = [StockEntry.objects.create(stock=row, system_id=who.campaign.system, **values, **source)
                   for source in found]
        return {'id': str(row.pk), 'entryIds': [str(entry.pk) for entry in created]}
    entry = _entry(row, payload.get('entryId'))
    version(entry, payload)
    if action == 'entry-remove':
        entry.delete()
        return {'id': str(row.pk)}
    if 'price' in payload:
        entry.price = amount(payload['price'])
    if 'quantity' in payload:
        entry.quantity = quantity(payload['quantity'])
    if 'hidden' in payload:
        entry.hidden = boolean(payload['hidden'])
    entry.version += 1
    entry.save(update_fields=['price', 'quantity', 'hidden', 'version'])
    return {'id': str(row.pk), 'entryId': str(entry.pk), 'version': entry.version}


def validate_record(record):
    """Apply the limits above to one untrusted archive record."""
    fields = record['fields']
    if type(fields.get('version')) is not int or not 1 <= fields['version'] < 2 ** 31:
        raise MapError(_INVALID)
    if record['model'] == 'gravewright_trade.stock':
        names = ('name', 'description', 'money', 'currency', 'rate', 'open')
        if fields.get('kind') != 'merchant' or set(names) - set(fields):
            raise MapError(_INVALID)
        clean({name: fields[name] for name in names})
        return
    title(fields.get('name'))
    title(fields.get('type'), 80)
    document(fields.get('data'))
    amount(fields.get('price'))
    quantity(fields.get('quantity'))
    boolean(fields.get('hidden'))


def public_state(campaign_id, user_id, scene_id=None):
    """Authorized extension entry point; raw membership-based helpers stay internal."""
    from gravewright.table.domain import state as read
    return read(campaign_id, user_id, 'trade', scene_id)


def public_command(campaign_id, user_id, action, data, request_id):
    """Use the shared transaction, permission and idempotency boundary."""
    from gravewright.table.domain import command as execute
    return execute(campaign_id, user_id, 'trade', action, data, request_id)
