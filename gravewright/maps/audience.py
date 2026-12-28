"""Campaign broadcast, explicit player scene destinations and the maps players open themselves.

The GM decides where a player is: the broadcast, or a scene assigned to them. From there
the player may move between the maps of the same larger map that the GM opened to players
(the scene setting ``playerNavigation``). A player still reads one scene at a time.
"""
from django.db.models import Value
from django.db.models.functions import Coalesce

from gravewright.campaigns.models import Membership
from .models import Broadcast, Scene, SceneAssignment, SceneNavigation


def assigned(who):
    """The scene the GM chose for this member."""
    if who.role == 'player':
        assigned = SceneAssignment.objects.filter(
            membership=who, scene__campaign_id=who.campaign_id,
        ).select_related('scene').first()
        if assigned:
            return assigned.scene
    broadcast = Broadcast.objects.filter(campaign_id=who.campaign_id).select_related('scene').first()
    return broadcast.scene if broadcast else None


def destination(who):
    """The scene this member is in: the one the GM chose, or an open map they moved to."""
    base = assigned(who)
    # Nobody leaves a closed map, so the common case costs no further query.
    if who.role != 'player' or base is None or base.settings.get('playerNavigation') is not True:
        return base
    chosen = SceneNavigation.objects.filter(membership=who).exclude(scene=None).values_list('scene_id', flat=True).first()
    if chosen is None or chosen == base.pk:
        return base
    # Checked on every read: closing the map, or any map change by the GM, brings the player back.
    return next((row for row in open_maps(who, base) if row.pk == chosen), base)


def open_maps(who, base=None):
    """The maps a player may move between, their own included; none when theirs is closed."""
    from gravewright.table.ownership import resource_allows
    from .layers import parents
    if base is None:
        base = assigned(who)
    if who.role != 'player' or base is None or base.settings.get('playerNavigation') is not True:
        return []
    tree = parents(who.campaign_id)

    def root(pk):
        while tree.get(pk) is not None:
            pk = tree[pk]
        return pk
    top = root(base.pk)
    rows = [row for row in Scene.objects.filter(campaign_id=who.campaign_id, visibility='players',
                                                settings__playerNavigation=True)
            if root(row.pk) == top and resource_allows(who, 'scenes', row, default='read')]
    return rows if any(row.pk == base.pk for row in rows) else []


def trail(who):
    """The open maps as their trail shows them. A closed map in between is not mentioned."""
    from .layers import parents
    rows = open_maps(who)
    if len(rows) < 2:
        return []
    tree, known = parents(who.campaign_id), {row.pk for row in rows}

    def above(pk):
        pk = tree.get(pk)
        while pk is not None and pk not in known:
            pk = tree.get(pk)
        return str(pk) if pk else None
    return [{'id': str(row.pk), 'name': row.name, 'parentId': above(row.pk)} for row in rows]


def navigate(who, scene_id):
    """Move a player to an open map; None returns to the scene the GM chose."""
    from .services import MapError
    from gravewright.journals.services import identifier
    base = assigned(who)
    wanted = identifier(scene_id) if scene_id is not None else None
    if wanted is None or base is not None and wanted == base.pk:
        SceneNavigation.objects.filter(membership=who).delete()
        return base
    row = next((row for row in open_maps(who, base) if row.pk == wanted), None)
    if row is None:
        raise MapError('Scene not found or access denied.', 'not_found')
    SceneNavigation.objects.update_or_create(membership=who, defaults={'scene': row})
    return row


def broadcast(who, row):
    """A table-wide activation reunites players, clearing individual destinations."""
    Broadcast.objects.update_or_create(campaign_id=who.campaign_id, defaults={'scene': row})
    SceneAssignment.objects.filter(membership__campaign_id=who.campaign_id).delete()
    SceneNavigation.objects.filter(membership=who).update(scene=None)
    SceneNavigation.objects.filter(membership__campaign_id=who.campaign_id, membership__role='player').delete()


def assign(who, row, player_ids):
    from .services import MapError
    from gravewright.journals.services import identifier
    from gravewright.table.ownership import resource_allows

    if not isinstance(player_ids, list) or not 1 <= len(player_ids) <= 1000:
        raise MapError('Select one or more players.')
    ids = [identifier(value) for value in player_ids]
    members = list(Membership.objects.filter(campaign_id=who.campaign_id, role='player', user_id__in=ids))
    if len(set(ids)) != len(ids) or len(members) != len(ids):
        raise MapError('Select players from this campaign.')
    if any(not resource_allows(member, 'scenes', row, default='read') for member in members):
        raise MapError('A selected player cannot access this scene.', 'forbidden')
    for member in members:
        SceneAssignment.objects.update_or_create(membership=member, defaults={'scene': row})
    SceneNavigation.objects.filter(membership__in=members).delete()


def players(campaign_id):
    from gravewright.table.ownership import resource_allows

    members = Membership.objects.filter(campaign_id=campaign_id, role='player').select_related('user').annotate(
        identification_color=Coalesce('user__preferences__ping_color', Value('#f2c679')),
    ).order_by('user__name', 'user_id')
    assignments = dict(SceneAssignment.objects.filter(membership__campaign_id=campaign_id).values_list('membership_id', 'scene_id'))
    active = Broadcast.objects.filter(campaign_id=campaign_id).values_list('scene_id', flat=True).first()
    scenes = {row.pk: row for row in Scene.objects.filter(
        campaign_id=campaign_id, visibility='players',
    ).only('id', 'campaign_id')}
    moved = set(SceneNavigation.objects.filter(
        membership__campaign_id=campaign_id, membership__role='player',
    ).exclude(scene=None).values_list('membership_id', flat=True))
    result = []
    for member in members:
        row = destination(member) if member.pk in moved else scenes.get(assignments.get(member.pk, active))
        row = scenes.get(row.pk) if row else None
        visible = row is not None and resource_allows(member, 'scenes', row, default='read')
        result.append({'id': str(member.user_id), 'name': member.user.name or 'Player',
                       'color': member.identification_color, 'sceneId': str(row.pk) if visible else None})
    return result


def color_changed(user_id):
    """Refresh campaign directories after a player changes identification color."""
    from django.db import transaction
    from gravewright.realtime.dispatch import send
    for campaign_id in Membership.objects.filter(user_id=user_id, role='player').values_list('campaign_id', flat=True):
        transaction.on_commit(lambda campaign_id=campaign_id: send(campaign_id, {'type': 'room.maps'}), robust=True)
