"""Available campaign systems from the host and installed module manifests.

Choosing a system identifies its documents and activates its installed browser
package when the campaign form is saved.
"""
from copy import deepcopy
import re

from gravewright.modules.models import ModuleSet, Package
from gravewright.modules.packages import compatible


from .systems import bundled, bundled_descriptors


def native_ruleset():
    provider = bundled('')
    return deepcopy(provider['descriptor']) if provider else None


def activate_selected_system(campaign, previous_system=None, *, new=False):
    """Select system code alongside document types, retaining unrelated modules.

    A new table also starts with the installed language packages on; its GM can
    turn them off in the table modules panel.
    """
    from gravewright.modules.packages import host
    current = ModuleSet.objects.filter(campaign=campaign).first()
    modules = dict(current.modules) if current else {}
    replacements = dict(current.replacements) if current else {}
    if new:
        for package in Package.objects.filter(revoked=False).exclude(locale_catalogs={}).order_by('pk'):
            if compatible(package.manifest.get('sdk', {}).get('requires')):
                modules.setdefault(package.module_id, package.version)
    if previous_system and previous_system != campaign.system:
        modules.pop(previous_system, None)
        replacements = {key: value for key, value in replacements.items() if value != previous_system}
    if campaign.system and not bundled(campaign.system) and campaign.system not in modules:
        descriptor = get_ruleset(campaign.system)
        if descriptor is None:
            return
        modules[campaign.system] = descriptor['version']
    if modules != (current.modules if current else {}) or replacements != (current.replacements if current else {}):
        host().configure(campaign.pk, modules, replacements, current.revision if current else '0')


def _descriptor(package):
    """Project an eligible installed release into the campaign system contract."""
    manifest = package.manifest
    system = manifest.get('system')
    if not isinstance(system, dict) or not compatible(manifest.get('sdk', {}).get('requires')):
        return None
    if bundled(package.module_id) or manifest.get('id') != package.module_id:
        return None
    if manifest.get('version') != package.version or not re.fullmatch(
            r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)', package.version):
        return None
    return {
        'systemId': manifest['id'],
        'title': manifest['name'],
        'version': manifest['version'],
        'actorTypes': system['actorTypes'],
        'itemTypes': system.get('itemTypes', []),
        **{key: deepcopy(system[key]) for key in ('combat', 'travel', 'trade') if key in system},
    }


def list_rulesets():
    """Read currently eligible releases, keeping the newest version of each ID.

    Registered provider identities are reserved. No marketplace configuration or remote
    request is needed to discover packages that were already installed.
    """
    latest = {}
    for package in Package.objects.filter(revoked=False).only('module_id', 'version', 'manifest'):
        descriptor = _descriptor(package)
        if descriptor is None:
            continue
        # Releases use stable semver; integer tuples avoid treating 1.9 as newer than 1.10.
        version = tuple(map(int, package.version.split('.')))
        if package.module_id in latest and latest[package.module_id][0] >= version:
            continue
        latest[package.module_id] = (version, descriptor)
    installed = sorted((row for _, row in latest.values()), key=lambda row: (row['title'].casefold(), row['systemId']))
    return [*bundled_descriptors(), *installed]


def get_ruleset(system_id='', *, campaign_id=None):
    """Resolve table types from its active release, otherwise the newest installed.

    An unavailable selected release never silently falls back to another version.
    """
    provider = bundled(system_id)
    if provider:
        return deepcopy(provider['descriptor'])
    if not system_id:
        return None
    if campaign_id is not None:
        modules = ModuleSet.objects.filter(campaign_id=campaign_id).values_list('modules', flat=True).first() or {}
        if system_id in modules:
            package = Package.objects.filter(
                module_id=system_id, version=modules[system_id], revoked=False,
            ).only('module_id', 'version', 'manifest').first()
            return _descriptor(package) if package else None
    return next((row for row in list_rulesets() if row['systemId'] == system_id), None)
