"""The update analysis the VTT leaves for its launcher, turned into plain text."""
import json
import tomllib

from scripts.launcher.languages import UPDATE_NOTICE

MAX_BYTES = 1024 * 1024
GROUPS = ('stops', 'may', 'changes')


def read(root):
    """Return the analysis written for the installed version, or None."""
    path = root / 'data/launcher/update.json'
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        value = json.loads(path.read_text(encoding='utf-8'))
        installed = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
        if value.get('currentVersion') != installed or value.get('status') not in (
                'available', 'current', 'ahead-of-channel', 'failed'):
            return None
        if value['status'] == 'available':
            describe(value, 'en')
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        # Without a readable analysis the launcher keeps its ordinary screen.
        return None
    return value


def headline(value, language):
    """One line about the last check, or two when a version is available."""
    texts = UPDATE_NOTICE[language]
    if value['status'] == 'available':
        summary, _ = describe(value, language)
        return f"{texts['available'].format(version=value['availableVersion'])}\n{summary}"
    return texts['current' if value['status'] != 'failed' else 'offline' if value.get('offline') else 'failed']


def describe(value, language):
    """Return ``(summary, [(title, [(text, note)])])`` in one launcher language."""
    texts = UPDATE_NOTICE[language]

    def sentence(item):
        names = {'name': item['name'], 'version': item['version']}
        if item['kind'] == 'texts':
            line = texts['text' if item['count'] == 1 else 'texts'].format(**names, count=item['count'])
        elif item['kind'] == 'api':
            apis = item['apis']
            if len(apis) == 1:
                line = texts['api_' + item['state']].format(**names, api=apis[0]['name'], release=apis[0]['version'])
            else:
                listed = ', '.join(f"{api['name']} ({api['version']})" for api in apis)
                line = texts['apis_' + item['state']].format(**names, api=listed)
        else:
            line = texts['package'].format(**names)
        tables = ', '.join(item['tables'])
        return f"{line} {texts['tables'].format(tables=tables) if tables else texts['no_tables']}"

    def note(item, group):
        if 'newer' not in item:
            return texts['no_marketplace']
        found, none = ('compatible', 'no_compatible') if group == 'stops' else ('newer', 'no_newer')
        return texts[found].format(version=item['newer']) if item['newer'] else texts[none]

    def row(item, group):
        if item['kind'] == 'change':
            message = item['text'].get(language) or item['text'].get(language.split('-')[0]) or item['text']['en']
            return f"{texts['area_' + item['area']]}: {message}", ''
        return sentence(item), note(item, group)

    groups = [(texts[name], [row(item, name) for item in value[name]]) for name in GROUPS if value[name]]
    missing = list(dict.fromkeys(texts[item['reason']].format(version=item['version']) for item in value['missing']))
    totals = [texts[name + '_total'].format(count=len(value[name])) for name in GROUPS if value[name]]
    summary = ' · '.join(totals) or ('' if missing else texts['unaffected'])
    return '\n'.join(filter(None, [summary, *missing])), groups
