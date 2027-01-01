"""Per-scene encounter order, initiative and turn-driven effect advancement.

Internal commands receive a validated membership from table.domain. Public wrappers
supply current authorization, serialization and idempotent command handling."""

from copy import deepcopy
from gravewright.campaigns.models import Membership
from gravewright.campaigns.variants import resolve as variant_policy
from gravewright.campaigns.read_scope import scope as read_scope
from gravewright.table.domain import manage, version, identifier, MapError, number, boolean
from gravewright.maps.services import scene
from gravewright.tokens import death_markers, services as tokens, visibility
from gravewright.tokens.models import Token
from gravewright.dice.engine import evaluate
from .models import Sighting
from . import scene_context
from gravewright.actors import services as actors
from gravewright.actors.models import Actor
from gravewright.dice.grammar.errors import RollError
from .providers import get as combat_provider
import math
import re
import uuid


def initiative_score(entry):
    try:
        value = float(entry.get('initiative'))
        return value if math.isfinite(value) else -float('inf')
    except (TypeError, ValueError):
        return -float('inf')


def system_combat(who):
    from gravewright.campaigns.systems import bundled
    module = bundled(who.campaign.system)
    if module:
        return module.get('combat') or {}
    from gravewright.campaigns.catalog import get_ruleset
    descriptor = get_ruleset(who.campaign.system, campaign_id=who.campaign_id) or {}
    combat = descriptor.get('combat', {})
    return {'formula': combat.get('formula', ''), 'manual_input': combat.get('manualInput', 'text'),
            'show_roll': combat.get('showRoll', True),
            'requires_provider': combat.get('requiresProvider', False)}


def system_provider(who):
    from gravewright.campaigns.systems import resolve_system_id
    provider = combat_provider(resolve_system_id(who.campaign.system))
    if system_combat(who).get('requires_provider') and provider is None:
        raise MapError('The selected system requires its server extension to be enabled.', 'unavailable')
    return provider


def configuration(who, row=None):
    provider = system_combat(who)
    # Encounter identity belongs to state, not the user-editable configuration.
    stored = {key: value for key, value in row.config.items() if key != '_encounter_id'} if row else {}
    config = {'formula': provider.get('formula', ''), **stored}
    return {**config, 'input': 'roll' if config['formula'] else provider.get('manual_input', 'text'),
            'can_roll': provider.get('show_roll', True),
            'system_id': who.campaign.system}


def roll_initiative(who, formula, data, *, conditions=()):
    try:
        provider = system_combat(who)
        roll = provider.get('roll')
        if roll:
            result = roll(formula, data)
        else:
            implementation = system_provider(who)
            if implementation and implementation.prepare_initiative:
                try:
                    prepared = implementation.prepare_initiative(formula, deepcopy(data), conditions=deepcopy(conditions))
                    if not isinstance(prepared, (tuple, list)) or len(prepared) != 2:
                        raise ValueError('Invalid initiative preparation result.')
                    formula, data = prepared
                    if not isinstance(formula, str) or len(formula) > 500 or not isinstance(data, dict):
                        raise ValueError('Invalid initiative preparation result.')
                except ValueError as error:
                    raise MapError(str(error)) from None
            def attribute(match):
                value = data
                for key in match.group(1).split('.'):
                    value = value.get(key, 0) if isinstance(value, dict) else 0
                if type(value) not in (int, float) or abs(value) > 1e6 or not math.isfinite(value):
                    raise MapError('Invalid initiative attribute.')
                return f'({value})'
            expression = re.sub(r'@([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)*)', attribute, formula)
            result = evaluate(expression, 1)['value']['value']
        return number(result, -1e6, 1e6)
    except RollError as error:
        raise MapError(str(error)) from None


def identity(entry):
    return entry.get('tokenId') or entry.get('actorId')


def actor_for(entry):
    if entry.get('tokenId'):
        token = Token.objects.select_related('actor').filter(pk=entry['tokenId']).first()
        return token.actor if token else None
    return Actor.objects.filter(pk=entry.get('actorId')).first()


def variant_combatants(who, target, entries):
    """Resolve eligible participant identities in bounded queries."""
    policy=variant_policy(who.campaign)
    if not policy:
        return {identity(entry) for entry in entries}
    token_ids=[entry['tokenId'] for entry in entries if entry.get('tokenId')]
    actor_ids=[entry['actorId'] for entry in entries if not entry.get('tokenId') and entry.get('actorId')]
    allowed={str(token.pk) for token in Token.objects.filter(pk__in=token_ids,scene_id__in=scene_context.scenes(target)).select_related('actor') if policy.matches(tokens.data(token))}
    allowed.update(str(actor.pk) for actor in policy.filter_queryset(Actor.objects.filter(pk__in=actor_ids,campaign_id=who.campaign_id).only('pk')))
    return allowed



def read_defeats(entries, markers):
    """Fill each token's "defeated" from its death marker, the only record of it.

    A participant without a token has no marker, so its own entry keeps the flag.
    """
    for entry in entries:
        if entry.get('tokenId'):
            entry['defeated'] = markers.get(str(entry['tokenId'])) is not None


def without_token_defeats(entries):
    """Entries as stored: a token's derived flag never becomes a second record."""
    return [{key:value for key,value in entry.items() if key!='defeated'} if entry.get('tokenId') else entry
            for entry in entries]


# Stored combatant fields players may read; anything else stays with the GM.
PLAYER_ENTRY_FIELDS = ('tokenId', 'actorId', 'initiative', 'defeated', 'hidden')


def combatant_name(token, actor, who, controlled):
    """Apply the token label rule, so the tracker cannot name a masked participant."""
    if token:
        return tokens.display_name(token, who, own=controlled)
    config = actor.data.get('token')
    display = config.get('display') if isinstance(config, dict) else None
    masked = isinstance(display, dict) and not display.get('name', True)
    return '' if masked and not controlled else actor.name


def shown_actor(entry, token, actor, who, controlled):
    """Name the actor of a row only to members the token rule lets know it."""
    known = tokens.shown_actor(token, who, controlled) if token else str(actor.pk)
    return {'actor_id': known, **({'actorId': known} if 'actorId' in entry else {})}


def unseen_row(entry, token, who):
    """A listed participant out of sight: who it is and when it acts, nothing else."""
    actor = token.actor
    return {'tokenId': entry['tokenId'], 'initiative': entry.get('initiative'), 'defeated': False, 'hidden': False,
            'id': entry['tokenId'], 'token_id': entry['tokenId'],
            'actor_id': str(actor.pk) if actors.access(actor, who) else None,
            'portrait_url': actors.image_url(actor, 'token') or actors.image_url(actor, 'portrait'),
            'name': combatant_name(token, actor, who, False),
            'conditions_count': 0, 'bars': [], 'bar': None, 'death_marker': None, 'canControl': False}


def condition_count(token, actor, who):
    """Count only the conditions this member can see on the token itself."""
    conditions = token.conditions if token else actor.data.get('conditions', [])
    if who.role == 'gm':
        return len(conditions)
    return sum(not isinstance(row, dict) or row.get('visible_to', 'everyone') == 'everyone' for row in conditions)


def sightings(who, target, row, participants):
    """Which token participants this player's board shows, and which the tracker lists.

    A participant enters the tracker when first seen and stays until combat ends or
    the GM removes it. Player characters are always listed. ``None`` instead of the
    first set means the scene hides nobody from this member.
    """
    visible = visibility.allowed(target, who)
    if who.role == 'gm' or not visibility.dynamic(target):
        return visible, set()
    # Participants in plain sight are remembered even without darkness, because the
    # GM may turn the lights off later in the same combat.
    shown = {token.pk for entry, token in participants
             if token and not token.hidden and not entry.get('hidden') and (visible is None or token.pk in visible)}
    known = set(row.sightings.filter(user_id=who.user_id).values_list('token_id', flat=True))
    if shown - known:
        Sighting.objects.bulk_create([Sighting(encounter=row, user_id=who.user_id, token_id=pk)
                                      for pk in shown - known], ignore_conflicts=True)
    return visible, known | shown


def lists(token, who):
    """Whether this member's tracker names a token their board may not show."""
    row = scene_context.find(token.scene)
    entry = next((entry for entry in row.combatants if entry.get('tokenId') == str(token.pk)), None) if row else None
    if token.pk in visibility.veiled(token.scene, who) or not entry or entry.get('hidden') or token.hidden or not tokens.variant_visible(token, who):
        return False
    return (visibility.player_character(token.actor, who)
            or row.sightings.filter(user_id=who.user_id, token=token).exists())


def player_order(rows, sources, row):
    """Rebuild turn order from the visible rows, as if nobody else took part.

    ``sources`` gives each row's place in the stored order. While a participant the
    member cannot see acts, the last visible one stays current; when that one
    belongs to the previous round, the round has not visibly advanced either.
    Returns the displayed turn and round.
    """
    turn, round_number = 0, row.round
    if rows and row.active:
        eligible = [index for index, entry in enumerate(rows)
                    if not entry.get('defeated') or sources[index] == row.turn] or list(range(len(rows)))
        earlier = [index for index in eligible if sources[index] <= row.turn]
        if earlier:
            turn = earlier[-1]
        elif row.round > 1:
            turn, round_number = eligible[-1], row.round - 1
        else:
            # Nobody visible has acted yet: the first visible participant opens combat.
            turn = eligible[0]
    following = next((index % len(rows) for index in range(turn + 1, turn + len(rows))
                      if not rows[index % len(rows)].get('defeated')), None)
    for index, entry in enumerate(rows):
        current = row.active and index == turn
        entry.update(position=index + 1, current=current, is_current=current,
                     is_next=row.active and index == following, has_acted=row.active and index < turn,
                     can_move_up=index > 0, can_move_down=index < len(rows) - 1)
    return turn, round_number


@read_scope()
def state(who, scene_id=None):
    if not scene_id:return dict(encounterId=None,active=False,round=0,turn=0,combatants=[],version=0)
    target=scene(scene_id,who);row=scene_context.find(target)
    if not row:return dict(sceneId=str(target.pk),encounterId=None,active=False,round=0,turn=0,combatants=[],version=0,config=configuration(who))
    rows=[];sources=[]
    # Read each participant and its images once per projection, including tokens
    # sharing an actor. Recipient filtering below remains independent of this batch.
    token_ids = [entry['tokenId'] for entry in row.combatants if entry.get('tokenId')]
    token_rows = {token.pk: token for token in Token.objects.filter(pk__in=token_ids, scene_id__in=scene_context.scenes(target))
                  .select_related('actor', 'scene').prefetch_related('actor__assets')}
    read_defeats(row.combatants, {str(pk): token.death_marker for pk, token in token_rows.items()})
    next_index=next(((row.turn+offset)%len(row.combatants) for offset in range(1,len(row.combatants))
                     if not row.combatants[(row.turn+offset)%len(row.combatants)].get('defeated')),None)
    participants = [(entry, token_rows.get(uuid.UUID(str(entry['tokenId']))) if entry.get('tokenId') else None)
                    for entry in row.combatants]
    actor_ids = [entry['actorId'] for entry, token in participants if token is None and entry.get('actorId')]
    actor_rows = {actor.pk: actor for actor in Actor.objects.filter(pk__in=actor_ids, campaign_id=who.campaign_id)
                  .prefetch_related('assets')}
    policy=variant_policy(who.campaign)
    visible, listed = sightings(who, target, row, [(entry, token) for entry, token in participants
                                                  if token is None or token.scene_id == target.pk])
    covered = (visibility.marked if who.role == 'gm' else visibility.veiled)(target, who)
    for index, (entry, token) in enumerate(participants):
        actor = token.actor if token else actor_rows.get(uuid.UUID(str(entry['actorId']))) if entry.get('actorId') else None
        if not actor:continue
        # A shared turn order never authorizes reading another floor's token.
        if who.role!='gm' and token and token.scene_id!=target.pk:continue
        if policy and not policy.matches(tokens.data(token) if token else actor.data):continue
        if who.role!='gm' and (entry.get('hidden') or (token.hidden if token else not actors.access(actor,who))):continue
        if token and visible is not None and token.pk not in visible:
            # The fog hides a participant as completely as the GM's own switch does.
            if token.pk in covered:continue
            if token.pk not in listed and not visibility.player_character(actor, who):continue
            sources.append(index)
            rows.append(unseen_row(entry, token, who))
            continue
        data=tokens.presentation(token) if token else {}
        controlled=tokens.control(token,who) if token else actors.access(actor,who,True)
        source_bars=(data if token else actor.data).get('bars',{})
        bars=source_bars.get('bar_1',{}) if isinstance(source_bars,dict) else {}
        if not isinstance(bars, dict) or any(type(bars.get(key)) not in (int,float) or not math.isfinite(bars[key]) for key in ('value','max')):
            bars={}
        maximum=bars.get('max',0);value=bars.get('value',0)
        resources=[]
        for slot in ('bar_1','bar_2'):
            resource=source_bars.get(slot) if isinstance(source_bars,dict) else None
            if controlled and isinstance(resource,dict) and all(type(resource.get(key)) in (int,float) and math.isfinite(resource[key]) for key in ('value','max')) and resource['max']>0:
                resources.append(dict(slot=slot,value=resource['value'],max=resource['max'],percent=resource['value']/resource['max']*100))
        gm=who.role=='gm'
        current=row.active and index==row.turn
        # Players receive an explicit field list; stored entries never pass through whole.
        stored=entry if gm else {key:entry[key] for key in PLAYER_ENTRY_FIELDS if key in entry}
        sources.append(index)
        rows.append({'position':len(rows)+1,'conditions_count':condition_count(token,actor,who),
            'bars':resources,
            'bar':{'value':value,'max':maximum,'percent':value/maximum*100} if controlled and maximum>0 else None,
            'is_next':row.active and index==next_index,'has_acted':row.active and index<row.turn,
            **stored,**({'under_fog':token is not None and token.pk in covered} if gm else {}),'id':identity(entry),'token_id':entry.get('tokenId'),**shown_actor(entry,token,actor,who,controlled),
            'portrait_url':actors.image_url(actor,'token') or actors.image_url(actor,'portrait'),
            'name':(data.get('token',{}).get('name') or actor.name) if gm else combatant_name(token,actor,who,controlled),
            'death_marker':death_markers.project(
                token.death_marker if token else death_markers.DEFAULTS if entry.get('defeated') else None,
                who.campaign_id),
            'canControl':controlled,'current':current,'is_current':current,
            'can_move_up':index>0,'can_move_down':index<len(row.combatants)-1})
    # Old active encounters get a stable read-only fallback until their next start.
    display_turn=row.turn;display_round=row.round
    if who.role!='gm':
        display_turn,display_round=player_order(rows,sources,row)
    elif policy:
        display_turn=next((index for index,entry in enumerate(rows) if entry['is_current']),0)
        visible_ids={entry['id'] for entry in rows}
        next_id=next((identity(row.combatants[(row.turn+offset)%len(row.combatants)])
                      for offset in range(1,len(row.combatants))
                      if identity(row.combatants[(row.turn+offset)%len(row.combatants)]) in visible_ids
                      and not row.combatants[(row.turn+offset)%len(row.combatants)].get('defeated')),None)
        for entry in rows:entry['is_next']=row.active and entry['id']==next_id
    encounter_id = row.config.get('_encounter_id') or (f'legacy:{row.scene_id}' if row.active else None)
    return dict(sceneId=str(target.pk),encounterId=encounter_id,active=row.active,round=display_round,turn=display_turn,combatants=rows,current_name=next((c['name'] for c in rows if c['is_current']),''),next_name=next((c['name'] for c in rows if c['is_next']),''),version=row.version,config=configuration(who, row))


def command(who,action,p):
    target=scene(p.get('sceneId'),who)
    row,created=scene_context.get_or_create(target)
    if not created:version(row,p)
    token_ids=[entry['tokenId'] for entry in row.combatants if entry.get('tokenId')]
    read_defeats(row.combatants, {str(pk): marker for pk, marker in
        Token.objects.filter(pk__in=token_ids).values_list('pk','death_marker')})
    config = configuration(who, row)
    allowed_ids=variant_combatants(who,target,row.combatants)
    available=lambda entry: identity(entry) in allowed_ids
    first_available=next((index for index,entry in enumerate(row.combatants) if available(entry)),None)
    if action in ('remove','initiative','toggle','order-up','order-down','set-turn') or action=='roll' and p.get('scope')=='one':
        if p.get('tokenId',p.get('actorId')) not in allowed_ids:
            raise MapError('Combatant not found.', 'not_found')
    if who.role!='gm':
        if action!='next' or not row.active or not row.combatants:raise MapError('Only the GM can manage combat.', 'forbidden')
        active=row.combatants[row.turn]
        token=tokens.get(active['tokenId'],who) if active.get('tokenId') else None
        controlled=tokens.control(token,who) if token else actors.access(actors.get(active['actorId'],who),who,True)
        if not controlled:raise MapError('It is not your turn.', 'forbidden')
    for old in row.history:
        if 'tokenId' not in old and 0<=old.get('turn',-1)<len(row.combatants):
            old['tokenId']=identity(row.combatants[old['turn']])
    previous_round=row.round
    skipped_entries=[]
    current_id=identity(row.combatants[row.turn]) if row.combatants and row.turn<len(row.combatants) else None
    previous_entry=deepcopy(row.combatants[row.turn]) if row.combatants and row.turn<len(row.combatants) else None
    if action=='add':
        if p.get('tokenId'):
            token=tokens.get(p['tokenId'],who)
            if not scene_context.scenes(target).filter(pk=token.scene_id).exists():raise MapError('Token is not in this scene.')
            entry=dict(tokenId=str(token.pk))
        else:
            actor=actors.get(p.get('actorId'),who)
            entry=dict(actorId=str(actor.pk))
        if not any(identity(c)==identity(entry) for c in row.combatants):
            if len(row.combatants)>=64:raise MapError('Combatant limit reached.')
            row.combatants.append(dict(**entry,initiative=None,defeated=False,hidden=False))
    elif action=='remove':
        row.combatants=[c for c in row.combatants if identity(c)!=p.get('tokenId',p.get('actorId'))];row.turn=min(row.turn,max(0,len(row.combatants)-1))
        if p.get('tokenId'):row.sightings.filter(token_id=p['tokenId']).delete()
    elif action=='configure':
        formula=p.get('formula','')
        if not isinstance(formula,str) or len(formula)>120:raise MapError('Invalid initiative formula.')
        formula = formula.strip()
        if formula:roll_initiative(who, formula, {})
        row.config={**row.config, 'formula':formula}
    elif action=='initiative':
        entry=next((c for c in row.combatants if identity(c)==p.get('tokenId',p.get('actorId'))),None)
        if not entry:raise MapError('Combatant not found.')
        entry['initiative']=number(p.get('value'),-1e6,1e6) if config['input'] != 'text' else str(p.get('value',''))[:24]
        if config['input'] != 'text':
            row.combatants.sort(key=initiative_score,reverse=True)
            row.turn=next((i for i,c in enumerate(row.combatants) if identity(c)==current_id),0) if row.active else 0
    elif action=='roll':
        if not config['formula']:raise MapError('Configure an initiative formula first.')
        scope=p.get('scope','all')
        if scope not in ('all','missing','npcs','one'):raise MapError('Invalid initiative scope.')
        if scope=='one' and not any(identity(entry)==p.get('tokenId',p.get('actorId')) for entry in row.combatants):
            raise MapError('Combatant not found.')
        for entry in row.combatants:
            if not available(entry):continue
            if scope=='one' and identity(entry)!=p.get('tokenId',p.get('actorId')):continue
            if scope=='missing' and entry.get('initiative') is not None:continue
            if scope=='npcs':
                actor=actor_for(entry)
                if not actor:continue
                player_ids=set(str(i) for i in Membership.objects.filter(campaign_id=who.campaign_id,role='player').values_list('user_id',flat=True))
                if any(actor.permissions.get(i, actor.permissions.get('default', 'none'))=='owner' for i in player_ids):continue
            token=Token.objects.select_related('actor').filter(pk=entry['tokenId'],scene_id__in=scene_context.scenes(target)).first() if entry.get('tokenId') else None
            actor=token.actor if token else actor_for(entry)
            if not actor:continue
            entry['initiative']=roll_initiative(who,config['formula'],tokens.data(token) if token else actor.data,
                                               conditions=token.conditions if token else ())
        row.combatants.sort(key=initiative_score,reverse=True)
        row.turn=next((i for i,c in enumerate(row.combatants) if identity(c)==current_id),0) if row.active else 0
    elif action=='toggle':
        entry=next((c for c in row.combatants if identity(c)==p.get('tokenId',p.get('actorId'))),None)
        if not entry:raise MapError('Combatant not found.')
        if 'hidden' in p:entry['hidden']=boolean(p['hidden'])
        if 'defeated' in p:
            defeated=boolean(p['defeated'])
            # Marking an already marked token keeps the mark the GM or a module gave it.
            if entry.get('tokenId') and defeated!=entry['defeated']:
                death_markers.apply(who,[tokens.get(entry['tokenId'],who)],
                    dict(death_markers.DEFAULTS) if defeated else None,uuid.uuid4())
            entry['defeated']=defeated
    elif action in ('order-up','order-down','set-turn'):
        index=next((i for i,c in enumerate(row.combatants) if identity(c)==p.get('tokenId',p.get('actorId'))),None)
        if index is None:raise MapError('Combatant not found.')
        if action=='set-turn':row.turn=index
        else:
            indices=range(index-1,-1,-1) if action=='order-up' else range(index+1,len(row.combatants))
            target_index=next((candidate for candidate in indices if available(row.combatants[candidate])),index)
            row.combatants[index],row.combatants[target_index]=row.combatants[target_index],row.combatants[index]
    elif action in ('next-round','previous-round'):
        if not row.active:raise MapError('Combat has not started.')
        if first_available is None:raise MapError('Add combatants first.')
        if action=='next-round':skipped_entries=deepcopy([entry for entry in row.combatants[row.turn+1:] if available(entry)])
        row.history=(row.history+[dict(round=row.round,turn=row.turn,tokenId=identity(row.combatants[row.turn]))])[-256:];row.round=max(1,row.round+(-1 if action=='previous-round' else 1));row.turn=first_available
    elif action=='start':
        if first_available is None:raise MapError('Add combatants first.')
        row.config={**row.config, '_encounter_id':str(uuid.uuid4())}
        row.active=True;row.round=1;row.turn=first_available;row.history=[]
    elif action=='stop':
        row.active=False;row.round=0;row.turn=0;row.history=[];row.combatants=[]
        row.config.pop('_encounter_id', None)
        row.sightings.all().delete()
    elif action=='next':
        if not any(available(c) and not c.get('defeated') for c in row.combatants):raise MapError('No undefeated combatants.')
        if not row.active or not row.combatants:raise MapError('Combat has not started.')
        row.history=(row.history+[dict(round=row.round,turn=row.turn,tokenId=identity(row.combatants[row.turn]))])[-256:]
        for _ in row.combatants:
            row.turn+=1
            if row.turn>=len(row.combatants):row.turn=0;row.round+=1
            if not available(row.combatants[row.turn]):continue
            if not row.combatants[row.turn].get('defeated'):break
            skipped_entries.append(deepcopy(row.combatants[row.turn]))
    elif action=='previous':
        while row.history and row.history[-1].get('tokenId') not in allowed_ids:row.history.pop()
        if not row.history:raise MapError('No previous turn.')
        old=row.history.pop();row.round=old['round'];row.turn=next((i for i,c in enumerate(row.combatants) if identity(c)==old.get('tokenId')),min(old['turn'],max(0,len(row.combatants)-1)))
    else:raise MapError('Unknown combat command.')
    if action in ('remove','order-up','order-down'):
        # A position change must not silently hand the turn to another token.
        row.turn=next((i for i,c in enumerate(row.combatants) if identity(c)==current_id),row.turn)
        if not row.combatants:
            row.active=False;row.turn=0;row.round=0
        # Keep historical identities; discard only references to removed tokens.
        remaining={identity(c) for c in row.combatants}
        row.history=[old for old in row.history if old.get('tokenId') in remaining]
    if action in ('next','next-round') and row.combatants:
        from .conditions import advance as advance_conditions
        from .effects import advance
        boundary=row.round>previous_round
        provider=system_provider(who)
        ticked=set()
        def phase(name, entry, *, boundary=False, periodic=False):
            if not available(entry):return
            advance_conditions(row,name,entry,round_boundary=boundary)
            advance(row,name,entry,round_boundary=boundary,provider=provider,periodic=periodic,ticked=ticked)
        if previous_entry:
            phase('end',previous_entry,boundary=boundary)
        # Skipping a turn advances its explicit clocks without rolling damage.
        # The shared tick set prevents one linked actor clock counting twice.
        for skipped in skipped_entries:
            phase('start',skipped)
            phase('end',skipped)
        phase('start',row.combatants[row.turn],boundary=boundary,periodic=action=='next')
    row.combatants=without_token_defeats(row.combatants)
    row.version+=1;row.save()
    return state(who,str(target.pk))


def public_state(campaign_id, user_id, scene_id=None):
    """Authorized extension entry point; raw membership-based helpers stay internal."""
    from gravewright.table.domain import state as read
    return read(campaign_id,user_id,'combat',scene_id)


def public_command(campaign_id, user_id, action, data, request_id):
    """Use the shared transaction, permission and idempotency boundary."""
    from gravewright.table.domain import command as execute
    return execute(campaign_id,user_id,'combat',action,data,request_id)
