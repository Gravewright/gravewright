"""Recheck variant visibility before returning an existing mutation receipt."""
from gravewright.campaigns.variants import resolve
from gravewright.maps.services import MapError


def validate(who, resource, payload, result):
    policy = resolve(who.campaign)
    if not policy:
        return
    from gravewright.actors import services as actors
    from gravewright.actors.models import Actor
    from gravewright.items import services as items
    from gravewright.items.models import Item
    from gravewright.journals import services as journals
    from gravewright.journals.models import Journal
    from gravewright.tokens import services as tokens
    from gravewright.tokens.models import Token

    def check(kind, value):
        if not value:
            return
        model, service = {'actor': (Actor, actors), 'item': (Item, items),
                          'journal': (Journal, journals), 'token': (Token, tokens)}[kind]
        scope = {'scene__campaign_id': who.campaign_id} if kind == 'token' else {'campaign_id': who.campaign_id}
        # Deleted resources have no document to expose, and deletion retries
        # must acknowledge the completed operation without repeating it.
        if model.objects.filter(pk=journals.identifier(value), **scope).exists():
            service.get(value, who)

    def references(value):
        if not isinstance(value, dict):
            return
        token_id = value.get('tokenId') or value.get('token_id')
        if token_id:
            check('token', token_id)
        else:
            check('actor', value.get('actorId') or value.get('actor_id'))
        check('journal', value.get('journal_id'))
        for token_id in value.get('tokenIds', []):
            check('token', token_id)

    references(payload)
    references(result)
    for value in result.get('combatants', []):
        references(value)
    for value in result.get('batch', {}).get('results', []):
        references(value)
    for value in payload.get('entries', []):
        references(value)
    item = result.get('item')
    if isinstance(item, dict):
        if not policy.matches(item.get('data', {})):
            raise MapError('Item not found.', 'not_found')
        check('item', item.get('id'))
    if resource in ('actors', 'items', 'journals'):
        kind = {'actors': 'actor', 'items': 'item', 'journals': 'journal'}[resource]
        if not payload.get('tokenId'):
            check(kind, payload.get('id') or payload.get('actorId') or payload.get('journal_id'))
        check(kind, result.get('id') or result.get('journal_id'))
    if resource == 'tokens':
        check('token', payload.get('id'))
        for value in result.get('createdIds', []):
            check('token', value)
    if resource == 'compendiums' and result.get('kind') in ('actor', 'item', 'journal'):
        check(result['kind'], result.get('id'))
