"""Installation settings edited in Settings and applied without a restart.

The owner's values live in a JSON file inside the installation
(``settings.GRAVEWRIGHT_CONFIGURATION_FILE``, ``data/configuration.json`` by
default). Every process reads it when it changes, so a value applies to the next
request or command without touching the database on hot paths. A value missing
from the file falls back to its built-in default in config/settings.py, which
still honours a line of the same name in an older .env until the owner saves
Settings once.

Code reads these values through ``runtime.NAME`` instead of ``settings.NAME``.
"""

import json
import math
import os
import secrets
import threading
import time
from pathlib import Path

from django.conf import settings

from config.options import BY_KEY, ENV_NAMES, GROUPS, MB, OPTIONS, RETIRED

_lock = threading.Lock()
_cache = {'key': None, 'checked': (None, 0.0), 'data': {'revision': 0, 'values': {}, 'legacy': {}}}
# Another process's save is seen within this many seconds; this process's own saves at once.
RECHECK_SECONDS = .5


class ConfigurationError(Exception):
    def __init__(self, code, message, status=400, field=None):
        super().__init__(message)
        self.code, self.message, self.status, self.field = code, message, status, field


def _path():
    return Path(settings.GRAVEWRIGHT_CONFIGURATION_FILE)


def _stored():
    """The saved values, reloaded whenever the file changes on disk."""
    path = _path()
    now = time.monotonic()
    if _cache['checked'][0] == str(path) and now - _cache['checked'][1] < RECHECK_SECONDS:
        return _cache['data']
    _cache['checked'] = (str(path), now)
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
    except FileNotFoundError:
        key = (str(path), None, None)
    if _cache['key'] == key:
        return _cache['data']
    data = {'revision': 0, 'values': {}, 'legacy': {}}
    if key[1] is not None:
        try:
            loaded = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, UnicodeError, ValueError) as error:
            raise ConfigurationError('unreadable', f'Could not read the settings file {path}: {error}', 500) from error
        if isinstance(loaded, dict) and isinstance(loaded.get('values'), dict):
            # Values written by a newer or edited file are checked again; invalid ones are ignored.
            values = {}
            for name, value in loaded['values'].items():
                if name in BY_KEY:
                    try:
                        values[name] = _stored_value(BY_KEY[name], value)
                    except ConfigurationError:
                        continue
            carried = loaded.get('legacy') if isinstance(loaded.get('legacy'), dict) else {}
            data = {'revision': loaded.get('revision', 0) if type(loaded.get('revision')) is int else 0,
                    'values': values,
                    'legacy': {name: value for name, value in carried.items()
                               if isinstance(name, str) and isinstance(value, str)}}
    _cache.update(key=key, data=data)
    return data


def _stored_value(option, value):
    """Validate a value in its stored form (bytes for sizes, None for lossless quality)."""
    if option.kind == 'bytes':
        if type(value) is not int or not option.minimum * MB <= value <= option.maximum * MB:
            raise ConfigurationError('invalid_value', 'Invalid value.', field=option.key)
        return value
    if option.kind == 'quality':
        if value is None:
            return None
        if type(value) is not int or not 1 <= value <= option.maximum:
            raise ConfigurationError('invalid_value', 'Invalid value.', field=option.key)
        return value
    if option.kind == 'domains':
        if not isinstance(value, list):
            raise ConfigurationError('invalid_value', 'Invalid value.', field=option.key)
        return tuple(value)
    return _edited_value(option, value)


def _edited_value(option, value):
    """Validate a value as the Settings form sends it; returns the stored form."""
    from .network import clean_domain
    if option.kind == 'bool':
        if type(value) is not bool:
            raise ConfigurationError('invalid_value', 'Choose on or off.', field=option.key)
        return value
    if option.kind == 'int':
        if type(value) is not int or not option.minimum <= value <= option.maximum:
            raise ConfigurationError('out_of_range', 'Use a whole number from {minimum} to {maximum}.',
                                     field=option.key)
        return value
    if option.kind == 'bytes':
        if (type(value) not in (int, float) or not math.isfinite(value)
                or not option.minimum <= value <= option.maximum):
            raise ConfigurationError('out_of_range', 'Use a size from {minimum} to {maximum} MB.', field=option.key)
        return max(1, round(value * MB))
    if option.kind == 'quality':
        if type(value) is not int or not 0 <= value <= option.maximum:
            raise ConfigurationError('out_of_range', 'Use a whole number from {minimum} to {maximum}.',
                                     field=option.key)
        return value or None
    if option.kind == 'choice':
        if value not in option.choices:
            raise ConfigurationError('invalid_value', 'Choose one of the options.', field=option.key)
        return value
    if option.kind == 'domains':
        if not isinstance(value, list) or len(value) > option.maximum:
            raise ConfigurationError('invalid_value', 'List up to {maximum} addresses.', field=option.key)
        try:
            return tuple(sorted({clean_domain(item) for item in value if isinstance(item, str) and item.strip()}))
        except ValueError:
            raise ConfigurationError('invalid_address', 'One of the addresses is not a valid domain or IP address.',
                                     field=option.key) from None
    raise ConfigurationError('invalid_value', 'Invalid value.', field=option.key)


class Runtime:
    """``runtime.NAME``: the owner's value for an option, else the setting of that name."""

    def __getattr__(self, name):
        if name in BY_KEY:
            values = _stored()['values']
            if name in values:
                return values[name]
        return getattr(settings, name)


runtime = Runtime()


def legacy(name):
    """An installation name, language or privacy switch from an older .env.

    The Runner carries these into the configuration file when it shrinks .env;
    other installations still have them in .env until the owner saves Settings.
    """
    carried = _stored()['legacy'].get(name)
    if carried is not None:
        return carried
    path = getattr(settings, 'GRAVEWRIGHT_ENV_FILE', None)
    if not path:
        return None
    try:
        from dotenv import dotenv_values
        value = dotenv_values(path, interpolate=False).get(name)
    except (OSError, UnicodeError):
        return None
    return value.strip() if isinstance(value, str) and value.strip() else None


def _env_file_names():
    path = getattr(settings, 'GRAVEWRIGHT_ENV_FILE', None)
    if not path:
        return set()
    try:
        from dotenv import dotenv_values
        return {name for name, value in dotenv_values(path, interpolate=False).items() if value is not None}
    except (OSError, UnicodeError):
        return set()


def _display(option, value):
    if option.kind == 'bytes':
        megabytes = value / MB
        return int(megabytes) if megabytes == int(megabytes) else round(megabytes, 4)
    if option.kind == 'quality':
        return value or 0
    if option.kind == 'domains':
        return list(value)
    return value


def describe():
    """Every option with its value and where that value comes from, grouped by tab."""
    data = _stored()
    env_names = _env_file_names()
    groups = {group: [] for group in GROUPS}
    for option in OPTIONS:
        saved = option.key in data['values']
        from_env = ENV_NAMES[option.key] in env_names or ENV_NAMES[option.key] in os.environ
        value = runtime.__getattr__(option.key)
        groups[option.group].append({
            'key': option.key, 'kind': option.kind, 'label': option.label, 'help': option.help,
            'unit': option.unit, 'minimum': option.minimum, 'maximum': option.maximum,
            'choices': list(option.choices), 'value': _display(option, value),
            'source': 'saved' if saved else 'env' if from_env else 'default',
        })
    # Lines of the installation's .env that Settings replaced or that no longer do anything.
    obsolete = sorted({name for name in RETIRED if name in env_names}
                      | {ENV_NAMES[key] for key in data['values'] if ENV_NAMES[key] in env_names})
    from .network import local_addresses
    return {'revision': data['revision'], 'groups': groups, 'obsoleteEnv': obsolete,
            'network': {'port': settings.GRAVEWRIGHT_PORT, 'addresses': local_addresses()}}


def save(revision, changes):
    """Validate and store the owner's changes; a stale revision is refused so nothing is overwritten."""
    if type(revision) is not int or not isinstance(changes, dict) or len(changes) > len(OPTIONS):
        raise ConfigurationError('invalid_input', 'Invalid settings.')
    unknown = set(changes) - set(BY_KEY)
    if unknown:
        raise ConfigurationError('invalid_input', 'Invalid settings.')
    cleaned = {}
    for name, value in changes.items():
        cleaned[name] = _edited_value(BY_KEY[name], value)
    with _lock:
        current = _stored()
        if revision != current['revision']:
            raise ConfigurationError('version_conflict', 'Settings were changed elsewhere. Review them and save again.',
                                     409)
        values = {**current['values'], **cleaned}
        merged = {option.key: values.get(option.key, getattr(settings, option.key)) for option in OPTIONS}
        _check_together(merged)
        payload = {'revision': current['revision'] + 1,
                   'values': {name: list(value) if isinstance(value, tuple) else value
                              for name, value in sorted(values.items())},
                   'legacy': current['legacy']}
        _write(payload)
    return describe(), sorted(cleaned)


def _check_together(values):
    if values['JOIN_CODE_DEFAULT_EXPIRES_HOURS'] > values['JOIN_CODE_MAX_EXPIRES_HOURS']:
        raise ConfigurationError('inconsistent', 'The default join code lifetime cannot exceed the longest one.',
                                 field='JOIN_CODE_DEFAULT_EXPIRES_HOURS')
    if values['BUILDER_MAX_PIXELS'] > values['GRAVEWRIGHT_MAP_MAX_PIXELS']:
        raise ConfigurationError('inconsistent', 'The generated scene size cannot exceed the largest map image.',
                                 field='BUILDER_MAX_PIXELS')
    if values['PROCEDURAL_MAX_OBJECTS'] > values['BUILDER_MAX_OBJECTS']:
        raise ConfigurationError('inconsistent', 'A procedural map cannot have more objects than a project.',
                                 field='PROCEDURAL_MAX_OBJECTS')
    if values['GRAVEWRIGHT_MAP_TILER'] == 'vips':
        from gravewright.maps.tiling import _load_vips
        if _load_vips() is None:
            raise ConfigurationError('vips_missing', 'libvips is not installed on this computer.',
                                     field='GRAVEWRIGHT_MAP_TILER')


def _write(payload):
    path = _path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f'{path.name}.{secrets.token_hex(6)}.tmp')
        try:
            with open(temporary, 'w', encoding='utf-8') as stream:
                json.dump(payload, stream, indent=2, sort_keys=True, ensure_ascii=False)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError as error:
        raise ConfigurationError('write_failed', f'Could not save the settings file {path}: {error}', 500) from error
    _cache['key'] = None
    _cache['checked'] = (None, 0.0)
