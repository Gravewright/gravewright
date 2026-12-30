"""The list of changes each release publishes, read before installing it.

``Gravewright-<version>-changes.json`` states the module SDK the release brings,
what breaks or changes, the module APIs removed or altered and the interface
texts it adds. This file has no Django imports: the release build uses it too.
"""

import json
import re

from .release_metadata import normalize_version, update_version_is_valid

FORMAT = 1
MAX_BYTES = 256 * 1024
MAX_CHANGES = 200
MAX_APIS = 500
MAX_TEXTS = 5000
AREAS = ('modules', 'campaign', 'game', 'settings')
SEVERITIES = ('breaks', 'changes')

_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
_LOCALE = re.compile(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*')
_API = re.compile(r'[A-Za-z]\w*(?:\.[A-Za-z]\w*)+', re.ASCII)
_SDK = re.compile(r'(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})', re.ASCII)


def asset_name(version):
    return f'Gravewright-{version}-changes.json'


def sdk_version(value):
    match = _SDK.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError('sdk must be a stable MAJOR.MINOR.PATCH version')
    return tuple(map(int, match.groups()))


def _text(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(ord(char) < 32 and char != '\n' for char in value)):
        raise ValueError('Invalid text')
    return value


def _list(value, limit, name):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(f'{name} must be a list of up to {limit} entries')
    return value


def _change(value):
    if not isinstance(value, dict):
        raise ValueError('Each change must be an object')
    identifier = value.get('id')
    if not isinstance(identifier, str) or len(identifier) > 80 or not _ID.fullmatch(identifier):
        raise ValueError('Invalid change id')
    if value.get('area') not in AREAS or value.get('severity') not in SEVERITIES:
        raise ValueError(f'Invalid area or severity: {identifier}')
    text = value.get('text')
    if not isinstance(text, dict) or 'en' not in text or len(text) > 50:
        raise ValueError(f'English text is required: {identifier}')
    if any(not isinstance(locale, str) or not _LOCALE.fullmatch(locale) for locale in text):
        raise ValueError(f'Invalid language: {identifier}')
    return {'id': identifier, 'area': value['area'], 'severity': value['severity'],
            'text': {locale: _text(message, 400) for locale, message in text.items()}}


def _apis(value, name):
    rows = _list(value, MAX_APIS, name)
    if any(not isinstance(row, str) or len(row) > 120 or not _API.fullmatch(row) for row in rows):
        raise ValueError(f'Invalid API name in {name}')
    return sorted(set(rows))


def parse(raw, version):
    """Validate the bytes one release published; unknown keys are ignored."""
    if len(raw) > MAX_BYTES:
        raise ValueError(f'The list of changes exceeds {MAX_BYTES} bytes')
    try:
        value = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, RecursionError, json.JSONDecodeError) as error:
        raise ValueError('The list of changes is not valid JSON') from error
    if not isinstance(value, dict) or value.get('format') != FORMAT or isinstance(value.get('format'), bool):
        raise ValueError('Unsupported format')
    if value.get('version') != version:
        raise ValueError('The list of changes belongs to another version')
    sdk_version(value.get('sdk'))
    changes = [_change(row) for row in _list(value.get('changes'), MAX_CHANGES, 'changes')]
    if len({row['id'] for row in changes}) != len(changes):
        raise ValueError('Repeated change id')
    api = value.get('api', {})
    if not isinstance(api, dict):
        raise ValueError('api must be an object')
    texts = _list(value.get('texts', []), MAX_TEXTS, 'texts')
    return {
        'version': version, 'sdk': value['sdk'], 'changes': changes,
        'api': {'removed': _apis(api.get('removed', []), 'api.removed'),
                'changed': _apis(api.get('changed', []), 'api.changed')},
        'texts': sorted({_text(row, 4000) for row in texts}),
    }


def merge(releases):
    """Join the lists of consecutive releases, oldest first, without repeating.

    The latest wording of an id wins and a break stays a break. Each API keeps
    the first version that removed or changed it.
    """
    changes, removed, changed, texts = {}, {}, {}, set()
    for release in releases:
        for row in release['changes']:
            earlier = changes.get(row['id'])
            if earlier and earlier['severity'] == 'breaks':
                row = {**row, 'severity': 'breaks'}
            changes[row['id']] = row
        for name in release['api']['removed']:
            removed.setdefault(name, release['version'])
        for name in release['api']['changed']:
            changed.setdefault(name, release['version'])
        texts.update(release['texts'])
    return {'changes': list(changes.values()), 'removed': removed,
            'changed': {name: version for name, version in changed.items() if name not in removed},
            'texts': sorted(texts)}


def api_names(contract):
    """Every dotted name a module can reach through the browser contract.

    Data commands keep their wire names in the contract; ``modules`` states what a
    module calls them and adds the commands that act on the screen.
    """
    modules = contract.get('modules', {})
    renamed = {wire: name for name, wire in modules.get('domains', {}).items()}
    moved = modules.get('moved', {})
    names = set()
    for group in ('domains', 'reads', 'services', 'binary', 'global'):
        for domain, methods in contract.get(group, {}).items():
            names.update(moved.get(f'{domain}.{method}', f'{renamed.get(domain, domain)}.{method}')
                         for method in methods)
    for group in ('areas', 'instances', 'support'):
        for area, methods in modules.get(group, {}).items():
            names.update(f'{area}.{method}' for method in methods)
    for group in ('screen', 'live', 'renderer', 'database', 'pdf'):
        names.update(f'{group}.{method}' for method in modules.get(group, ()))
    return names


def check_sdk(release, contract, baseline):
    """Compare the module API with the previous release's and demand its number.

    A contract that ``replaces`` the released number starts its own numbering. That
    holds once: the baseline of the next release already carries the new number.
    """
    if release['sdk'] != contract['version']:
        raise ValueError(f"sdk {release['sdk']} differs from the module contract {contract['version']}")
    current, previous = sdk_version(release['sdk']), sdk_version(baseline['sdk'])
    names = api_names(contract)
    # The old baseline included this bare surface name. Published updaters only
    # accept dotted API names; its removal is covered by the registry it used.
    before = {'ui.register' if name == 'preferences' else name for name in baseline['api']}
    declared = set(release['api']['removed'])
    unlisted = sorted(before - names - declared)
    if unlisted:
        raise ValueError('Removed module APIs are missing from api.removed: ' + ', '.join(unlisted))
    present = sorted(declared & names)
    if present:
        raise ValueError('api.removed lists APIs that still exist: ' + ', '.join(present))
    if contract.get('replaces') == baseline['sdk']:
        return
    breaks = declared or any(row['area'] == 'modules' and row['severity'] == 'breaks'
                             for row in release['changes'])
    if breaks and current[0] <= previous[0]:
        raise ValueError(f"A break in the module API needs SDK {previous[0] + 1}.0.0; it is {release['sdk']}")
    if (names - before or release['api']['changed']) and current <= previous:
        raise ValueError(f"The module API changed since SDK {baseline['sdk']}; raise its number")
    if current < previous:
        raise ValueError('The SDK number went back')


def valid_version(value):
    return update_version_is_valid(value) and normalize_version(value) == value
