"""What a release does to the modules, systems and languages installed here."""

from functools import lru_cache
import os
import re

from gravewright.modules.marketplace import package_version
from gravewright.modules.models import ModuleSet, Package
from gravewright.modules.packages import SDK_VERSION, ModuleFailure, host, satisfies

from .release_changes import sdk_version

SOURCES = ('.js', '.mjs', '.py')


@lru_cache(maxsize=512)
def cited(directory, names):
    """The API names a package's own code mentions, such as ``i18n.register``.

    A package release never changes on disk, so one reading per release is
    enough. Code that reaches an API by another path is not recognized.
    """
    pending = {name: re.compile(r'\b' + r'\s*(?:\?\.|\.)\s*'.join(map(re.escape, name.split('.'))) + r'\b')
               for name in names}
    found = set()
    for folder, _, files in os.walk(directory):
        for file in sorted(files):
            if not pending:
                return frozenset(found)
            if not file.endswith(SOURCES):
                continue
            with open(os.path.join(folder, file), encoding='utf-8', errors='ignore') as stream:
                source = stream.read()
            for name in [name for name, pattern in pending.items() if pattern.search(source)]:
                found.add(name)
                del pending[name]
    return frozenset(found)


def installed_packages():
    """Releases in use at a table, or the newest installed one, with their tables."""
    tables = {}
    for row in ModuleSet.objects.select_related('campaign').order_by('campaign__name'):
        for module_id, version in row.modules.items():
            tables.setdefault((module_id, version), []).append(row.campaign.name)
    packages = list(Package.objects.filter(revoked=False))
    newest = {}
    for row in packages:
        if row.module_id not in newest or package_version(row.version) > package_version(newest[row.module_id]):
            newest[row.module_id] = row.version
    rows = [(row, tables.get((row.module_id, row.version), [])) for row in packages]
    rows = [(row, names) for row, names in rows if names or newest[row.module_id] == row.version]
    return sorted(rows, key=lambda item: (str(item[0].manifest.get('name') or '').casefold(),
                                          item[0].module_id, package_version(item[0].version)))


def _sdk(row):
    return row.manifest.get('sdk', {}).get('requires', '')


def _entry(row, tables, sdk, records):
    """``newer`` is a version, None when there is none, or absent when unknown."""
    result = {'id': row.module_id, 'name': row.manifest.get('name') or row.module_id,
              'version': row.version, 'tables': tables}
    if records is not None:
        newer = [record['version'] for record in records if record['id'] == row.module_id
                 and package_version(record['version']) > package_version(row.version)
                 and (sdk is None or satisfies(sdk, record['sdk']))]
        result['newer'] = max(newer, key=package_version, default=None)
    return result


def _directory(row):
    return str(host().directory / 'packages' / row.module_id / row.version / row.digest)


def analyse(pending, records=None):
    """Classify a pending update as ``stops``, ``may`` and ``changes``.

    ``pending`` is what the release check kept: the merged lists, the SDK of the
    release offered and the versions without a usable list. ``records`` are the
    Marketplace releases, or None when they could not be read.
    """
    result = {'stops': [], 'may': [], 'changes': [], 'missing': pending.get('missing', [])}
    sdk = sdk_version(pending['sdk']) if pending.get('sdk') else None
    texts = set(pending.get('texts', ()))
    removed, changed = pending.get('removed', {}), pending.get('changed', {})
    for row in pending.get('changes', ()):
        if row['severity'] == 'changes':
            result['changes'].append({'kind': 'change', 'area': row['area'], 'text': row['text']})
        elif row['area'] != 'modules':
            # A break in the module API is shown through the modules it reaches.
            result['stops'].append({'kind': 'change', 'area': row['area'], 'text': row['text']})
    for row, tables in installed_packages():
        if not satisfies(SDK_VERSION, _sdk(row)):
            continue  # It already stopped before this update.
        entry = _entry(row, tables, sdk, records)
        if sdk is not None and not satisfies(sdk, _sdk(row)):
            result['stops'].append({'kind': 'package', **entry})
            continue
        for names, target in ((removed, 'may'), (changed, 'changes')):
            apis = sorted(cited(_directory(row), tuple(sorted(names)))) if names else []
            if apis:
                result[target].append({'kind': 'api', **entry, 'state': 'removed' if target == 'may' else 'changed',
                                       'apis': [{'name': name, 'version': names[name]} for name in apis]})
        missing = max((len(texts - set(catalog.get('messages', ())))
                       for catalog in row.locale_catalogs.values()), default=0)
        if missing:
            result['changes'].append({'kind': 'texts', **entry, 'count': missing})
    return result


def stopped(seen=()):
    """Installed releases the running SDK refuses and nobody was told about yet."""
    return [_entry(row, tables, SDK_VERSION, None) for row, tables in installed_packages()
            if not satisfies(SDK_VERSION, _sdk(row)) and f'{row.module_id}@{row.version}' not in seen]


def marketplace_records():
    """Marketplace releases for :func:`analyse`, or None when it cannot be read."""
    from gravewright.modules.update_notifications import records
    try:
        status, rows = records()
    except (ModuleFailure, OSError):
        return None
    return rows if status == 'current' else None
