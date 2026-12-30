"""Bounded native triggers owned by the source command's transaction and receipt."""
from django.db import transaction

from .blueprint_actions import intelligent, live_objects
from .blueprint_runtime import MAX_CHAIN_OPERATIONS, element_state, operate
from .blueprints import has_event_path
from .services import MapError


EVENTS = {"scene:activate", "token:configure"}


def dispatch(scene, who, event, *, tokens=()):
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError('Native triggers require their command transaction.')
    if event not in EVENTS:
        raise ValueError('Unknown native blueprint trigger.')
    owners = [row for row in live_objects(scene)
              if intelligent(row) and has_event_path(row.data.get('blueprint'), event)]
    contexts = [{"tokenId": str(token.pk), "actorId": str(token.actor_id)} for token in tokens] if event == 'token:configure' else [None]
    if len(owners) * len(contexts) > MAX_CHAIN_OPERATIONS:
        raise MapError('The object blueprint chain exceeded 32 element operations.')
    for context in contexts:
        for owner in sorted(owners, key=lambda row: str(row.pk)):
            owner.refresh_from_db(fields=['data', 'version'])
            operate(scene, who, owner, element_state(owner), interact=False, trigger_event=event, context=context)
