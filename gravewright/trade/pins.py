"""Merchants and chests placed on a map: a scene object that names a stock.

A stock without a place is reached from anywhere. Once placed, a player reaches it only
where they see it: in the scene they are in, outside the fog, the unexplored cells and the
dark. The same answer decides what the board shows, what the shop list contains and
whether a trade is accepted.
"""

import math

from gravewright.campaigns.read_scope import reuse
from gravewright.maps.models import SceneObject
from gravewright.maps.objects import entry, get_object, number
from gravewright.maps.services import MapError, manage

from .models import Stock, StockEntry

KIND = 'stockPins'
SIZES = (.5, 8)  # Grid cells.


def rows(campaign_id):
    return SceneObject.objects.filter(scene__campaign_id=campaign_id, kind=KIND)


def placed(campaign_id):
    """IDs of the stocks that have a place on some map."""
    return reuse(('stock-places', campaign_id),
                 lambda: {row['stockId'] for row in rows(campaign_id).values_list('data', flat=True)})


def in_sight(who):
    """IDs of the stocks this player sees on the map they are in."""
    def compute():
        from gravewright.maps.concealment import shows_object
        from gravewright.maps.library_services import active_scene
        try:
            scene_id = active_scene(who)
        except MapError:
            return set()
        if scene_id is None:
            return set()
        return {row.data['stockId'] for row in rows(who.campaign_id).filter(scene_id=scene_id).select_related('scene')
                if shows_object(row.scene, who, row)}
    return reuse(('stocks-in-sight', who.pk), compute)


def out_of_reach(who):
    """IDs of the stocks a player may not know about because of where they stand."""
    away = placed(who.campaign_id)
    return away - in_sight(who) if away else set()


def visible(scene, who, objects):
    """The placed stocks of a scene, as this member's board shows them."""
    if not objects:
        return []
    stocks = {str(row.pk): row for row in Stock.objects.filter(campaign_id=scene.campaign_id)}
    # A player's empty chest may still have something hidden from them.
    entries = StockEntry.objects.filter(stock__campaign_id=scene.campaign_id, stock__kind='chest', stock__open=True)
    if who.role != 'gm':
        entries = entries.filter(hidden=False)
    filled = {key for key, row in stocks.items() if row.kind == 'chest' and row.open}
    if filled:
        filled = {str(pk) for pk in entries.values_list('stock_id', flat=True)} | {key for key in filled if stocks[key].money}
    from gravewright.maps import fog
    from gravewright.maps.concealment import shows_object
    cover = fog.current(scene) if who.role == 'gm' and fog.active(scene) else None
    result = []
    for obj in objects:
        stock = stocks.get(obj.data['stockId'])
        # The stock may have been left out of a copy of the campaign.
        if stock is None or who.role != 'gm' and not (stock.visible and shows_object(scene, who, obj)):
            continue
        row = {key: obj.data[key] for key in ('stockId', 'x', 'y', 'size')}
        row.update(id=str(obj.pk), kind=stock.kind, label=stock.name,
                   image=f'/game/map-assets/{stock.image_id}' if stock.image_id else None)
        if stock.kind == 'chest':
            row['look'] = 'closed' if not stock.open else 'open' if str(stock.pk) in filled else 'empty'
        if who.role == 'gm':
            row.update(version=obj.version, open=stock.open, shown=stock.shown,
                       covered=cover is not None and not cover.shape(fog.standing(scene, obj.data)))
        result.append(row)
    return result


def _clean(data, campaign_id):
    size = number(data.get('size', 1))
    if not SIZES[0] <= size <= SIZES[1]:
        raise MapError('Invalid size.')
    from gravewright.table.domain import identifier
    stock = Stock.objects.filter(pk=identifier(data.get('stockId')), campaign_id=campaign_id).first()
    if stock is None:
        raise MapError('Merchant or chest not found.', 'not_found')
    return {'stockId': str(stock.pk), 'x': number(data.get('x')), 'y': number(data.get('y')), 'size': size}


def apply(scene, who, env, action, data):
    manage(who)
    if action not in ('create', 'update', 'delete'):
        raise MapError('Unknown command.')
    fields = {'create': {'stockId', 'x', 'y', 'size'}, 'update': {'id', 'version', 'x', 'y', 'size'},
              'delete': {'id', 'version'}}[action]
    if set(data) - fields:
        raise MapError('Invalid merchant or chest.')
    obj = None if action == 'create' else get_object(scene, data.get('id'), KIND)
    if obj and data.get('version') != obj.version:
        raise MapError('This merchant or chest changed. Reopen it and try again.', 'conflict')
    if action == 'delete':
        obj.delete()
    elif obj:
        obj.data = _clean({**obj.data, **{key: data[key] for key in ('x', 'y', 'size') if key in data}}, scene.campaign_id)
        obj.version += 1
        obj.save()
    else:
        if scene.elements.count() >= 5000:
            raise MapError('Scene object limit reached.')
        obj = SceneObject.objects.create(scene=scene, kind=KIND, data=_clean(data, scene.campaign_id))
    env.version += 1
    env.save()
    return {'stockPin': None if action == 'delete' else entry(obj)}


def validate_archived(data):
    """Refuse a placed stock of an archive that this module could not have written."""
    if set(data) != {'stockId', 'x', 'y', 'size'} or not isinstance(data['stockId'], str):
        raise MapError('Invalid merchant or chest.')
    for key in ('x', 'y', 'size'):
        if isinstance(data[key], bool) or not isinstance(data[key], (int, float)) or not math.isfinite(data[key]):
            raise MapError('Invalid merchant or chest.')
    if not SIZES[0] <= data['size'] <= SIZES[1]:
        raise MapError('Invalid merchant or chest.')
