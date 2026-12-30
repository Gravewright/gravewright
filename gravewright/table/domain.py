"""Shared validation at the boundaries of table modules."""
import json
from copy import deepcopy
from django.db import transaction
from gravewright.campaigns.models import Campaign, Membership
from gravewright.journals.services import identifier, member
from gravewright.maps.models import Receipt
from gravewright.maps.services import MapError, title, color, manage
from gravewright.maps.objects import number, boolean, choice
from .models import ClockReceipt, ClueReceipt, MindMapReceipt


def version(row, payload):
    if type(payload.get('version')) is not int or row.version != payload['version']:
        raise MapError('This resource changed. Refresh before editing.', 'conflict')


def document(value, limit=256*1024):
    try:
        valid = isinstance(value, dict) and len(json.dumps(value, allow_nan=False).encode('utf-8')) <= limit
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise MapError('Invalid document.')
    return deepcopy(value)


def permissions(value, who):
    from .ownership import validate
    return validate(value, who, error_class=MapError)


def module(name):
    """Resolve a supported built-in table resource, not an installed extension package."""
    if name == 'clocks':
        from . import clocks
        return clocks
    if name == 'clues':
        from . import clues
        return clues
    if name == 'mindmaps':
        from . import mindmaps
        return mindmaps
    if name not in ('items','combat','cards','audio','compendiums','trade'):
        raise MapError('Unknown table module.')
    return __import__('gravewright.'+name+'.services', fromlist=['services'])


def state(campaign_id, user_id, name, scene_id=None, preview_token_id=None):
    """Resolve live membership before asking the named resource for a projection."""
    who = member(campaign_id, user_id)
    if name == "audio":
        return module(name).state(who, scene_id, preview_token_id)
    return module(name).state(who, scene_id)


def command(campaign_id, user_id, name, action, data, request_id):
    """Serialize a resource command and record its retry result before notification."""
    if name == 'combat' and action == 'roll-initiative-batch':
        # This GM-only result has an isolated receipt and live replay checks.
        from gravewright.combat.initiative_batch import execute
        return execute(campaign_id, user_id, data, request_id)
    if name == 'compendiums' and action == 'read':
        # Reads must recheck live grants, including when a caller reuses a
        # request ID. They neither create write receipts nor invalidate state.
        who = member(campaign_id, user_id)
        if not isinstance(data, dict):
            raise MapError('Invalid command.')
        identifier(request_id)
        return module(name).command(who, action, data) or {}
    prepared = None
    if name == 'compendiums' and action == 'import':
        who = member(campaign_id, user_id)
        from gravewright.journals.services import writable
        writable(who)
        if not isinstance(data, dict):
            raise MapError('Invalid command.')
        rid = identifier(request_id)
        previous = Receipt.objects.filter(campaign_id=campaign_id, user_id=user_id, request_id=rid).first()
        if previous:
            from .variant_replays import validate
            validate(who, name, data, previous.result)
            return previous.result
        prepared = module(name).prepare_import(who, data)
    return _write_command(campaign_id, user_id, name, action, data, request_id, prepared)


@transaction.atomic
def _write_command(campaign_id, user_id, name, action, data, request_id, prepared=None):
    """Recheck live permissions and receipts after acquiring the write lock."""
    Campaign.objects.select_for_update().get(pk=campaign_id)
    who = member(campaign_id, user_id)
    from gravewright.journals.services import writable
    writable(who)
    if not isinstance(action, str) or not isinstance(data, dict):
        raise MapError('Invalid command.')
    rid = identifier(request_id)
    # These projections include GM-only data. Each private domain has its own
    # cache, outside legacy cross-resource map/actor/native command receipts.
    receipt_model = {'clocks': ClockReceipt, 'clues': ClueReceipt, 'mindmaps': MindMapReceipt}.get(name, Receipt)
    previous = receipt_model.objects.filter(campaign_id=campaign_id,user_id=user_id,request_id=rid).first()
    if previous:
        from .variant_replays import validate
        validate(who, name, data, previous.result)
        if name in ('clocks', 'clues', 'mindmaps'):
            module(name).validate_replay(who, action, data, previous.result)
        if name == 'mindmaps':
            return module(name).replay_result(who, previous.result)
        return previous.result
    from gravewright.modules import document_events
    with document_events.operation(rid):
        captured = document_events.before(who, name, action, data)
        result = (module(name).command(who, action, data, prepared=prepared)
                  if name == 'compendiums' and action == 'import'
                  else module(name).command(who, action, data)) or {}
        document_events.after(who, name, action, data, result, rid, captured)
    receipt_model.objects.create(campaign_id=campaign_id,user_id=user_id,request_id=rid,result=result)
    if name == 'combat':
        from gravewright.modules.events import native_event
        native_event(who, name, action, data, rid)
    from gravewright.realtime.dispatch import changed
    changed(campaign_id,user_id,name,action,rid,result)
    return result
