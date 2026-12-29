"""What a creature leaves when it dies: a private copy of the drops linked to its sheet.

The death marker is the only trigger, whoever sets it. Each token has one loot, made the first
time it is marked, so five equal goblins leave five loots. Without the marker the loot cannot be
reached, and marking the token again shows the same one, with what was already taken missing.
"""

from gravewright.campaigns.read_scope import reuse, scope as read_scope
from gravewright.maps.services import MapError

from .models import Stock, StockEntry


def _public_name(token):
    """The name everybody reads on the token, or nothing while the name is masked."""
    from gravewright.tokens.services import presentation
    config = presentation(token)['token']
    if not config['display'].get('name', True):
        return ''
    name = token.actor.name if token.linked else config.get('name', token.actor.name)
    return name.strip()[:120] if isinstance(name, str) else ''


def fall(tokens):
    """Create the loot of marked tokens whose sheet has drops, inside the marker's transaction."""
    lists = {row.actor_id: row for row in Stock.objects.filter(
        kind='drops', actor_id__in={row.actor_id for row in tokens}).prefetch_related('entries')}
    if not lists:
        return
    done = set(Stock.objects.filter(token__in=tokens).values_list('token_id', flat=True))
    for token in tokens:
        source = lists.get(token.actor_id)
        entries = source.entries.all() if source else ()
        if token.pk in done or not entries and not (source and source.money):
            continue
        loot = Stock.objects.create(
            kind='loot', token=token, campaign_id=source.campaign_id, name=_public_name(token),
            description=source.description, image_id=source.image_id, money=source.money, currency=source.currency,
            open=source.open, shown=source.shown)
        StockEntry.objects.bulk_create([StockEntry(stock=loot, **{field: getattr(entry, field) for field in (
            'item_id', 'name', 'type', 'system_id', 'data', 'price', 'quantity', 'hidden')}) for entry in entries])


def filled(campaign_id, gm):
    """IDs of the open stocks with something to take. A player is not told about hidden items."""
    def compute():
        entries = StockEntry.objects.filter(stock__campaign_id=campaign_id, stock__open=True)
        if not gm:
            entries = entries.filter(hidden=False)
        return set(entries.values_list('stock_id', flat=True)) | set(
            Stock.objects.filter(campaign_id=campaign_id, open=True, money__gt=0).values_list('pk', flat=True))
    return reuse(('stocks-filled', campaign_id, gm), compute)


def look(stock, gm):
    return 'closed' if not stock.open else 'open' if stock.pk in filled(stock.campaign_id, gm) else 'empty'


def on_token(token, who):
    """The loot this member's board draws on a token it already received."""
    if token.death_marker is None:
        return None
    loots = reuse(('loots', who.campaign_id), lambda: {
        row.token_id: row for row in Stock.objects.filter(campaign_id=who.campaign_id, kind='loot').only(
            'kind', 'open', 'shown', 'token_id', 'campaign_id')})
    stock, gm = loots.get(token.pk), who.role == 'gm'
    if stock is None or not gm and not stock.visible:
        return None
    return {'stockId': str(stock.pk), 'look': look(stock, gm), **({'open': stock.open, 'shown': stock.shown} if gm else {})}


@read_scope()
def out_of_reach(who):
    """IDs of the loots whose creature this player does not see dead on the map they are in."""
    from gravewright.maps.library_services import active_scene
    from gravewright.tokens import services as tokens, visibility
    rows = list(Stock.objects.filter(campaign_id=who.campaign_id, kind='loot').select_related('token__scene', 'token__actor'))
    if not rows:
        return set()
    try:
        scene_id = active_scene(who)
    except MapError:
        scene_id = None
    return {str(row.pk) for row in rows if row.token is None or scene_id is None or row.token.scene_id != scene_id
            or row.token.death_marker is None or not tokens.variant_visible(row.token, who)
            or not visibility.receives(row.token, who)}
