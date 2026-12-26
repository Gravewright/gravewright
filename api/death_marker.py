"""Show, read and remove the death marker over scene tokens.

``get(campaign_id, user_id, token_ids)`` reads. ``set(campaign_id, user_id,
token_ids, options, request_id=...)`` and ``clear(campaign_id, user_id, token_ids,
request_id=...)`` need the GM, or ``system_id`` naming the campaign's active system.
"""
from gravewright.tokens.death_markers import clear, mark as set, read as get

__all__ = ['get', 'set', 'clear']
