"""Shrink an older installation's .env to the few lines it still needs.

Values that moved to Settings are copied into the installation's configuration
file (unless Settings already holds one), lines that no longer do anything are
dropped, and server paths that still hold their default are dropped too. A line
that cannot be converted, or a customized server path, is kept as it is. The
previous file is kept as a private copy in the data folder before .env is
rewritten. This module has no Django imports: the Runner calls it before the
server starts.
"""
import json
import os
import secrets
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from config.options import BY_KEY, ENV_KEEPS, ENV_NAMES, MB, RETIRED

# Server paths and switches that are read from the environment but belong in .env
# only when they differ from these defaults.
DEFAULTS = {
    'GRAVEWRIGHT_DATABASE': ('data/gravewright.sqlite3',), 'GRAVEWRIGHT_MEDIA_ROOT': ('data/media',),
    'GRAVEWRIGHT_MODULES_ROOT': ('', 'data/media/modules'), 'GRAVEWRIGHT_API_MODULES_ROOT': ('extensions/api',),
    'GRAVEWRIGHT_DJANGO_MODULES_ROOT': ('extensions/django',), 'GRAVEWRIGHT_CONTENT_ROOT': ('data/vtt/compendiums',),
    'GRAVEWRIGHT_SERVER_APPS': ('',), 'GRAVEWRIGHT_SERVER_APP_PATHS': ('',), 'GRAVEWRIGHT_REDIS_URL': ('',),
    'DJANGO_DEBUG': ('true', 'false'), 'GRAVEWRIGHT_RELEASES_REPOSITORY': ('Gravewright/gravewright',),
    'GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED': ('true',),
}
# Kept for the app: installation name, language and privacy switch move to the
# database the first time Settings → General or Privacy is saved.
LEGACY = ('APP_NAME', 'DEFAULT_LOCALE', 'PRIVACY_ENABLED')
TRUE = {'1', 'true', 'yes', 'y', 'on'}
FALSE = {'0', 'false', 'no', 'n', 'off'}


def stored_value(key, raw):
    """Convert one .env value to the form Settings stores; ``None`` when it is invalid."""
    option = BY_KEY[key]
    text = raw.strip()
    try:
        if option.kind == 'bool':
            return {**dict.fromkeys(TRUE, True), **dict.fromkeys(FALSE, False)}.get(text.lower())
        if option.kind == 'int':
            value = int(text)
            return value if option.minimum <= value <= option.maximum else None
        if option.kind == 'bytes':
            amount = Decimal(text) * MB
            value = int(amount)
            return value if amount == value and option.minimum * MB <= value <= option.maximum * MB else None
        if option.kind == 'quality':
            if not text:
                return 'lossless'
            value = int(text)
            return value if 1 <= value <= option.maximum else None
        if option.kind == 'choice':
            return text.lower() if text.lower() in option.choices else None
    except (ValueError, InvalidOperation):
        return None
    return None


def slim(env_path, configuration_path, template_path):
    """Rewrite ``env_path`` from the slim template; returns the names it removed."""
    from dotenv import dotenv_values

    env_path, configuration_path = Path(env_path), Path(configuration_path)
    if not env_path.exists():
        return []
    values = {name: value for name, value in dotenv_values(env_path, interpolate=False).items() if value is not None}
    removable = set(RETIRED)
    stored = _read(configuration_path)
    by_env = {env: key for key, env in ENV_NAMES.items()}
    # Byte limits written in bytes by even older installations.
    by_env.update({key: key for key, option in BY_KEY.items() if option.kind == 'bytes'})
    for name, raw in values.items():
        key = by_env.get(name)
        if key is None:
            continue
        value = raw if name == key and BY_KEY[key].kind == 'bytes' else None
        converted = stored_value(key, raw) if value is None else _bytes(raw, BY_KEY[key])
        if converted is None:
            continue
        stored['values'].setdefault(key, None if converted == 'lossless' else converted)
        removable.add(name)
    for name in LEGACY:
        if name in values and values[name].strip():
            stored['legacy'].setdefault(name, values[name].strip())
    for name, defaults in DEFAULTS.items():
        if name in values and values[name].strip() in defaults:
            removable.add(name)
    removed = sorted(name for name in values if name in removable and name not in ENV_KEEPS)
    if not removed:
        return []
    if stored['values'] or stored['legacy']:
        _write(configuration_path, stored)
    kept = {name: value for name, value in values.items() if name not in removable or name in ENV_KEEPS}
    backup = configuration_path.parent / f'.env.before-settings-{time.strftime("%Y%m%d-%H%M%S")}'
    _write_text(backup, env_path.read_text(encoding='utf-8'))
    _write_text(env_path, render(Path(template_path), kept))
    return removed


def render(template_path, values):
    """The slim template with this installation's values; other kept lines follow it."""
    lines, written = [], set()
    for line in template_path.read_text(encoding='utf-8').splitlines():
        assignment = line.strip()
        if assignment.startswith('# DJANGO_SECRET_KEY=') and 'DJANGO_SECRET_KEY' in values:
            assignment = assignment[2:]
        name = assignment.split('=', 1)[0].strip() if '=' in assignment and not assignment.startswith('#') else ''
        if name in values:
            lines.append(f'{name}={json.dumps(values[name], ensure_ascii=False)}')
            written.add(name)
        else:
            lines.append(line)
    extra = {name: value for name, value in values.items() if name not in written}
    if extra:
        lines += ['', '# Server settings kept from an earlier configuration.']
        lines += [f'{name}={json.dumps(value, ensure_ascii=False)}' for name, value in extra.items()]
    return '\n'.join(lines) + '\n'


def legacy(configuration_path, name):
    """An installation name, language or privacy switch carried over from an older .env."""
    return _read(Path(configuration_path))['legacy'].get(name)


def _bytes(raw, option):
    try:
        value = int(raw.strip())
    except ValueError:
        return None
    return value if option.minimum * MB <= value <= option.maximum * MB else None


def _read(path):
    try:
        loaded = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        loaded = {}
    except (OSError, UnicodeError, ValueError) as error:
        raise OSError(f'Could not read the settings file {path}: {error}') from error
    if not isinstance(loaded, dict):
        loaded = {}
    return {'revision': loaded.get('revision', 0) if type(loaded.get('revision')) is int else 0,
            'values': dict(loaded.get('values') or {}), 'legacy': dict(loaded.get('legacy') or {})}


def _write(path, data):
    _write_text(path, json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + '\n')


def _write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(f'{path.name}.{secrets.token_hex(6)}.tmp')
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
