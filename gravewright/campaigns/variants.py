"""Declarative table-wide document variants owned by the selected system package."""
from copy import deepcopy
from dataclasses import dataclass
import re

from django.db.models import Q

_PATH = re.compile(r'^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*){0,3}$')
_RESERVED = {'constructor', 'prototype', '__proto__'}


def _read(data, path):
    for part in path.split('.'):
        if not isinstance(data, dict):
            return None
        data = data.get(part)
    return data


def validate_manifest(manifest):
    """Validate cross-field relationships beyond the manifest JSON schema."""
    definition = manifest.get('system', {}).get('variants')
    content = manifest.get('content', {})
    if content.get('variant') and not (definition or content.get('requiresSystem')):
        raise ValueError('A content variant requires a system.')
    if definition is None:
        return
    for field in ('selectionPath', 'documentPath'):
        path = definition[field]
        if not _PATH.fullmatch(path) or '__' in path or _RESERVED.intersection(path.split('.')):
            raise ValueError('Invalid variant path.')
    if '\x00' in definition['storageKey']:
        raise ValueError('Invalid variant storage key.')
    values = definition['values']
    if definition['default'] not in values:
        raise ValueError('Invalid default variant.')
    collections = definition.get('collections', {})
    if (any(path not in content.get('compendiums', []) for path in collections)
            or any(value not in values for value in collections.values())
            or (content.get('variant') and content['variant'] not in values)):
        raise ValueError('Invalid collection variant.')


@dataclass(frozen=True)
class VariantPolicy:
    definition: dict
    selected: str

    @property
    def document_path(self):
        return self.definition['documentPath']

    def matches(self, data, fallback=None):
        """Missing tags are neutral; collection tags additionally restrict access."""
        if fallback not in (None, '') and fallback != self.selected:
            return False
        value = _read(data, self.document_path)
        return value in (None, '', self.selected)

    def filter_queryset(self, queryset, field='data'):
        path = field + '__' + self.document_path.replace('.', '__')
        return queryset.filter(Q(**{path: self.selected}) | Q(**{path: ''})
                               | Q(**{path: None}) | Q(**{path + '__isnull': True}))

    def stamp(self, data, fallback=None):
        """Copy a new document and retain its variant when its catalog disappears."""
        result = deepcopy(data)
        if _read(result, self.document_path) not in (None, ''):
            return result
        target = result
        parts = self.document_path.split('.')
        for part in parts[:-1]:
            if not isinstance(target.get(part), dict):
                target[part] = {}
            target = target[part]
        target[parts[-1]] = fallback or self.selected
        return result

    def prepare(self, data, previous=None, *, create=False):
        """Keep existing document tags and stamp only newly created documents."""
        if not self.matches(data):
            raise ValueError('Document variant is not selected.')
        previous_tag = _read(previous, self.document_path)
        if create or previous_tag not in (None, ''):
            return self.stamp(data, fallback=previous_tag)
        return deepcopy(data)


def resolve(campaign):
    """Resolve fresh outside a bounded socket projection read scope."""
    from .read_scope import reuse
    return reuse(('system-variant', str(campaign.pk), campaign.system), lambda: _resolve(campaign))


def _resolve(campaign):
    from .systems import resolve_system_id, bundled
    from gravewright.modules.models import ModuleSet, ModuleValue, Package
    system_id = resolve_system_id(campaign.system)
    if not system_id or bundled(system_id) is not None:
        return None
    selected = ModuleSet.objects.filter(campaign_id=campaign.pk).values_list('modules', flat=True).first() or {}
    version = selected.get(system_id) if isinstance(selected, dict) else None
    if not version:
        return None
    manifest = Package.objects.filter(module_id=system_id, version=version, revoked=False).values_list('manifest', flat=True).first()
    definition = (manifest or {}).get('system', {}).get('variants')
    if not definition:
        return None
    value = ModuleValue.objects.filter(campaign_id=campaign.pk, module_id=system_id,
                                      user_key='', key=definition['storageKey']).values_list('value', flat=True).first()
    selection = _read(value, definition['selectionPath'])
    # Old storage without the declared field uses the package's explicit default.
    # An invalid stored value fails closed instead of exposing both catalogs.
    return VariantPolicy(definition, definition['default'] if selection in (None, '') else selection)


def storage_change(campaign_id, module_id, user_id, key, action, value):
    """Validate the active system's shared selector and return its prior policy."""
    from .models import Campaign
    if str(user_id) != '':
        return None
    campaign = Campaign.objects.get(pk=campaign_id)
    from .systems import resolve_system_id
    if resolve_system_id(campaign.system) != module_id:
        return None
    policy = resolve(campaign)
    if policy is None or key != policy.definition['storageKey']:
        return None
    if action != 'delete':
        selection = _read(value, policy.definition['selectionPath'])
        if selection not in policy.definition['values']:
            from gravewright.modules.packages import ModuleFailure
            raise ModuleFailure('invalid_data')
    return policy


def notify_storage_change(campaign_id, policy, action, value):
    """Refresh dependent projections only after the selector successfully commits."""
    if policy is None:
        return
    selected = policy.definition['default'] if action == 'delete' else _read(value, policy.definition['selectionPath'])
    if selected == policy.selected:
        return
    from django.db import transaction
    from gravewright.realtime.dispatch import linked_mindmaps, next_revision, send
    event = {'type': 'room.changes', 'resource': 'compendiums', 'action': 'variant',
             'refresh': ['maps.layers', 'tokens', 'actors', 'journals', 'resources:items', 'resources:trade',
                         'resources:compendiums', 'resources:combat',
                         *(['resources:mindmaps'] if linked_mindmaps(campaign_id, 'compendiums', 'variant') else [])],
             'revision': next_revision(campaign_id)}
    transaction.on_commit(lambda: send(campaign_id, event), robust=True)
