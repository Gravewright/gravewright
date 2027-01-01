"""Post-commit invalidations shared by HTTP, sockets and Python extensions."""
import logging
from copy import deepcopy
from functools import lru_cache
from uuid import UUID
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import IntegrityError, connection, transaction
from django.db.models import F

logger = logging.getLogger(__name__)


def send(campaign_id, event):
    """Send an internal Channels event; callers choose the safe transaction boundary."""
    async_to_sync(get_channel_layer().group_send)(f'table.{UUID(str(campaign_id)).hex}', event)


def message(campaign_id, message_id):
    """Schedule delivery from the final committed message, including attached metadata."""
    from .outbox import enqueue
    enqueue(campaign_id, 'message', {'id': str(message_id)})


def handout(campaign_id, payload, request_id):
    """Persist a presentation's resource references, never its rendered content."""
    from .outbox import enqueue
    enqueue(campaign_id, 'handout', {'payload': payload, 'request_id': str(request_id)})


# Projections a socket can refresh after a commit, in delivery order: the board
# first, then directories and the scene list, then dependent resources (audio and
# combat near the end) and last what modules attach to all of it. `chat.history` is reloaded with the scene list it depends on.
PROJECTIONS = (
    'maps.layers', 'maps.hexes', 'tokens', 'actors', 'journals', 'maps', 'chat.history',
    'resources:items', 'resources:trade', 'resources:cards', 'resources:compendiums', 'resources:clocks',
    'resources:clues', 'resources:mindmaps', 'resources:audio', 'resources:combat', 'live',
)
# What a table shows from its active packages: document types, compendium content, trade
# rules and the documents that a rules variant filters. Read again when a package or its
# variant changes.
PACKAGE_PROJECTIONS = ('maps.layers', 'tokens', 'actors', 'journals', 'resources:items', 'resources:trade',
                       'resources:compendiums', 'resources:combat', 'live')
SHARED_RESOURCES = ('items', 'combat', 'cards', 'audio', 'compendiums')
# Commits that change nothing beyond the projections they refresh. A recipient whose
# projection stayed the same has nothing to read again. Any other commit may also change
# data that modules read separately, such as an actor's sheet, and always notifies.
STATE_ONLY = frozenset({('tokens', 'move'), ('tokens', 'teleport'), ('maps', 'objects'), ('maps', 'hexes'),
                        ('maps', 'travel')})
PLAYBACK = frozenset({'play', 'pause', 'stop', 'seek', 'volume'})


@lru_cache(maxsize=1024)
def _link_providers(mindmap_id, version, updated_at):
    """Resource directories one saved mind map links to; the key names its revision."""
    from gravewright.table.models import MindMap
    from gravewright.table.resource_links import RESOURCE_KINDS
    document = MindMap.objects.filter(pk=mindmap_id).values_list('document', flat=True).first() or {}
    return frozenset(RESOURCE_KINDS[link['kind']]['provider'] for node in document.get('nodes', [])
                     for link in node.get('links', []) if link.get('kind') in RESOURCE_KINDS)


def linked_mindmaps(campaign_id, resource, action):
    """Whether this commit may change what a mind map shows of its linked resources.

    Links carry each recipient's own label and availability. Campaigns whose mind maps
    link nothing pay one small query; a token's movement only matters to links whose
    visibility depends on where the tokens are.
    """
    if resource in ('chat', 'dice', 'library', 'live'):
        return False
    from gravewright.table.models import MindMap
    providers = frozenset().union(*(_link_providers(*row) for row in MindMap.objects.filter(
        campaign_id=campaign_id).values_list('pk', 'version', 'updated_at')))
    if resource == 'tokens' and action in ('move', 'teleport'):
        return not providers.isdisjoint(('scene', 'audio'))
    return bool(providers)


def trades(campaign_id):
    """Whether this campaign has a merchant that other resources may appear in."""
    from gravewright.trade.models import Stock
    return Stock.objects.filter(campaign_id=campaign_id).exists()


def refreshes(campaign_id, resource, action, result):
    """Projections that may change when ``resource``/``action`` commits.

    What a player sees through doors, walls and lights is personal, so it is not
    listed here: each socket adds tokens and combat when its own sight changed
    (``sight_changed`` in gravewright/realtime/consumers.py). Mind maps that link a
    changed resource are added after the commit (``linked_mindmaps``), and so is what
    modules attached to the board (``moves_live``).

    The table is declarative and lives in the core: system packages extend data
    through these generic resources, never through system-specific branches.
    """
    names = set()
    if resource == 'tokens' and action == 'death-marker':
        # Only the token's appearance and its turn in combat change.
        names = {'tokens', 'resources:combat'}
        if trades(campaign_id):
            names.add('resources:trade')  # A creature that dies may leave its loot.
    elif resource in ('actors', 'tokens'):
        # Presence handlers may change artwork and lights in the same operation.
        names = {'maps.layers', 'tokens', 'resources:audio'}
        if resource == 'tokens' and result.get('floorTransition'):
            names |= {'maps', 'chat.history', 'maps.hexes', 'resources:cards',
                      'resources:combat', 'resources:trade', 'live'}
        if resource != 'tokens' or action not in ('move', 'teleport'):
            # Moves keep actor sheets and combat projections unchanged.
            names |= {'actors', 'resources:combat'}
            if action in ('remove', 'actor.delete') and trades(campaign_id):
                names.add('resources:trade')  # Its loot goes with a token; its drops stay as a chest.
    elif resource == 'maps':
        if action == 'objects':
            names = {'maps.layers', 'resources:audio'}
            if 'stockPin' in result:
                names.add('resources:trade')  # A placed merchant is reached only where it is seen.
        elif action == 'hexes':
            # Only the GM is told (deliver_hexes); the scene list shows which map holds which.
            names = {'maps.hexes', 'maps'} if result.get('layers') else {'maps.hexes'}
            if result.get('board'):
                names.add('maps.layers')  # What the party knows is part of everyone's board.
        elif action == 'travel':
            names = {'maps.layers'}
        elif action in ('floor', 'convert-levels', 'stairs-create'):
            names = {'maps', 'chat.history', 'maps.layers', 'maps.hexes', 'tokens', 'resources:cards',
                     'resources:combat', 'resources:audio', 'resources:trade', 'live'}
        else:
            names = {'maps', 'chat.history'}
            if action in ('delete', 'folder-delete') or result.get('layers'):
                names.add('maps.hexes')
            if action in ('delete', 'folder-delete') and trades(campaign_id):
                names.add('resources:trade')  # Its merchants are placed nowhere again.
            if action == 'update':
                names |= {'maps.layers', 'resources:audio'}
                if result.get('levels'):
                    names |= {'tokens', 'resources:cards', 'resources:combat', 'resources:trade', 'live', 'maps.hexes'}
            if action in ('layer', 'move', 'delete', 'folder-delete'):
                names.add('resources:combat')  # A floor's membership in a building may change.
    elif resource == 'journals':
        names = {'journals'}
        # Journal/page grants, titles and board membership also change map locations.
        from gravewright.maps.models import SceneObject
        if result.get('map_locations_changed') or SceneObject.objects.filter(
                scene__campaign_id=campaign_id, kind='journalPins').exists():
            names |= {'maps.layers', 'resources:audio'}
    elif resource in ('clocks', 'clues', 'mindmaps', 'trade'):
        names = {f'resources:{resource}'}
        if result.get('board'):
            names.add('maps.layers')  # The merchant stands on a map.
        if result.get('loot'):
            names.add('tokens')  # The creature shows whether something is left.
    elif resource == 'compendiums' and action == 'import':
        # An import can merge a whole content archive: refresh everything it may touch.
        names = {f'resources:{name}' for name in SHARED_RESOURCES}
        if trades(campaign_id):
            names.add('resources:trade')
        names |= {'maps.layers', 'actors', 'tokens', 'journals'}
        if result.get('kind') == 'scene':
            names |= {'maps', 'chat.history'}
    elif resource == 'library':
        # A deleted image leaves the merchants that showed it.
        names = {'resources:trade'} if action == 'delete' and trades(campaign_id) else set()
        from gravewright.trade.pins import placed
        if names and placed(campaign_id):
            names.add('maps.layers')
    elif resource in SHARED_RESOURCES:
        # Measured with test_dispatch_dependencies: each resource changes its own
        # projection; cards on the scene, combat and the soundscape also appear in
        # the map layers. Playback alone changes only the audio projection.
        names = {f'resources:{resource}'}
        if resource == 'items' and trades(campaign_id):
            names.add('resources:trade')  # A shop shows the items it sells.
        if resource in ('combat', 'cards') or (resource == 'audio' and action not in PLAYBACK):
            names.add('maps.layers')
    return [name for name in PROJECTIONS if name in names]


def moves_live(campaign_id, resource, refresh):
    """Whether this commit may change who receives what modules attached to the board."""
    if resource not in ('actors', 'tokens', 'maps', 'compendiums') or not {'maps.layers', 'tokens', 'maps'} & set(refresh):
        return False
    from gravewright.modules.live import follows_board
    return follows_board(campaign_id)


def live_changed(campaign_id):
    """Deliver what modules share after this commit. Members it does not reach hear nothing."""
    envelope = {'type': 'room.changes', 'resource': 'live', 'action': 'write', 'refresh': ['live'], 'state_only': True}
    number = next_revision(campaign_id)
    if number is not None:
        envelope['revision'] = number
    from .outbox import enqueue
    if number is None:
        # A removed/nonexistent campaign has no durable owner for an intent.
        # Preserve the legacy best-effort invalidation used by host callers.
        transaction.on_commit(lambda: send(campaign_id, envelope), robust=True)
    else:
        enqueue(campaign_id, 'changes', envelope)


def revision(campaign_id):
    """The campaign's latest committed envelope number (0 before the first one)."""
    from .models import CampaignRevision
    return CampaignRevision.objects.filter(campaign_id=campaign_id).values_list('value', flat=True).first() or 0


def next_revision(campaign_id):
    """Advance the envelope counter inside the committing transaction.

    One statement while the write lock is held (UPDATE ... RETURNING); None when the
    campaign does not exist, so a notification never breaks the committing work.
    """
    from gravewright.campaigns.models import Campaign
    from .models import CampaignRevision
    rows = CampaignRevision.objects.filter(campaign_id=campaign_id)
    if connection.vendor in ('sqlite', 'postgresql'):
        key = CampaignRevision._meta.pk.target_field.get_db_prep_value(UUID(str(campaign_id)), connection)
        table = connection.ops.quote_name(CampaignRevision._meta.db_table)
        with connection.cursor() as cursor:
            cursor.execute(f'UPDATE {table} SET value = value + 1 WHERE campaign_id = %s RETURNING value', [key])
            row = cursor.fetchone()
        if row:
            return row[0]
    elif rows.update(value=F('value') + 1):
        return revision(campaign_id)
    if not Campaign.objects.filter(pk=campaign_id).exists():
        return None
    try:
        with transaction.atomic():
            CampaignRevision.objects.create(campaign_id=campaign_id, value=1)
        return 1
    except IntegrityError:
        rows.update(value=F('value') + 1)
        return revision(campaign_id)


def changed(campaign_id, user_id, resource, action, request_id, result=None, about=None):
    """Schedule one refresh envelope and trusted extension callbacks after commit.

    Each commit becomes a single ``room.changes`` event listing the projections to
    refresh, so a socket delivers each projection once. Handouts and chat messages
    keep their own events.

    ``about`` names the tokens and actors this commit touched, when it touched nothing
    else that members read separately. A member who can read none of them, and whose
    projections stayed the same, is not told that anything happened.
    """
    from gravewright.table.events import Change, resource_changed
    change = Change(UUID(str(campaign_id)), UUID(str(user_id)), resource, action, UUID(str(request_id)))
    result = deepcopy(result or {})
    events = []
    if resource == 'journals':
        if result.get('presentation'):
            events.append({'type':'room.handout','payload':result['presentation'],'request_id':str(request_id)})
        if result.get('message_id'):
            message(campaign_id, result['message_id'])
    refresh = refreshes(campaign_id, resource, action, result)
    if refresh:
        # The counter commits or rolls back with the change it numbers.
        envelope = {'type': 'room.changes', 'resource': resource, 'action': action, 'refresh': refresh}
        if (resource, action) in STATE_ONLY or resource in ('combat', 'cards', 'audio', 'trade'):
            envelope['state_only'] = True
        if about is not None:
            envelope['about'] = {kind: sorted({str(value) for value in ids}) for kind, ids in about.items()}
        number = next_revision(campaign_id)
        if number is not None:
            envelope['revision'] = number
        if resource == 'tokens' and result.get('teleports'):
            envelope.update(mapId=result['mapId'], teleports=result['teleports'])
        events.append(envelope)

    from .outbox import enqueue
    for event in events:
        if event['type'] == 'room.handout':
            handout(campaign_id, event['payload'], event['request_id'])
        elif 'revision' not in event:
            transaction.on_commit(lambda value=event: send(campaign_id, value), robust=True)
        else:
            enqueue(campaign_id, 'changes', event)

    def notify_extensions():
        for receiver, response in resource_changed.send_robust(sender=resource, change=change):
            if isinstance(response, Exception):
                logger.error('Extension change handler failed: %r', receiver, exc_info=(type(response),response,response.__traceback__))
    transaction.on_commit(notify_extensions, robust=True)
