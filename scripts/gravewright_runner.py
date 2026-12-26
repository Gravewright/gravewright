"""Prepare project-local data and supervise the local server and updates.

Native installers prepare the app; the generated Gravewright Runner launcher
only starts it. This helper is also portable for checks with --data-dir.
Configuration lives in the source checkout's .env; runtime data stays separate.
Default data, tools and caches belong to that checkout, never the user profile.
"""

import argparse
import base64
from contextlib import contextmanager
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
import webbrowser


ROOT = Path(__file__).resolve().parents[1]
LOGGER = logging.getLogger('gravewright.runner')
DEFAULT_MARKETPLACE_URL = (
    'https://raw.githubusercontent.com/Gravewright/marketplace/main/'
    'gravewright.marketplace.json'
)
DEFAULT_MARKETPLACE_KEYS_URL = (
    'https://raw.githubusercontent.com/Gravewright/marketplace/'
    '56aefb9db91666f7573bfdcdc2f6e9a6f2100527/trusted-keys.json'
)
# Reviewed official key addition, 2026-10-10: retain the existing key and trust
# the approved GitHub Actions signing key. Pin the immutable revision and bytes
# together so a later edit to main cannot break this installer's integrity check.
# https://github.com/Gravewright/marketplace/commit/56aefb9db91666f7573bfdcdc2f6e9a6f2100527
DEFAULT_MARKETPLACE_KEYS_SHA256 = '8f98a1bc4abf9c394b2818c9a34d28bb73cf39dd0b159a42ccb541b8a0b32815'
# Compare cached trust stores against the same reviewed public keys. A merged
# custom store has different bytes, so its file hash cannot establish this pin.
DEFAULT_MARKETPLACE_PUBLIC_KEYS = {
    'gravewright-2026': 'PXbpURq9J1jLkPnnwBVN/5B+zrb0p5MaWQAe/ltJ8LY=',
    'gravewright-2026-10': 'GEEbh7w29FAsH+XqMhGV+nlCZhroohrJEOwoNy5g48E=',
}
DEFAULT_MARKETPLACE_CHOICE = '.default-marketplace-choice'
TRANSLATOR = 'gravewright.translator'


class RunnerLanguage:
    """Use the project locale, with the installer's own texts before DB setup."""

    def __init__(self):
        self.locale = 'en'
        self.messages = {}

    def configure(self, locale):
        from scripts.launcher.languages import RUNNER
        self.locale = locale or 'en'
        self.messages = dict(RUNNER.get(self.locale, {}))

    def from_project(self):
        """The installation's language, resolved by saved_preferences()."""
        self.configure(saved_preferences()['default_locale'])

    def load_translator(self):
        from gravewright.modules.localization import catalogs
        catalog = catalogs().get(self.locale)
        if catalog:
            self.messages.update(catalog['messages'])

    def text(self, source, **values):
        translated = self.messages.get(source, source)
        try:
            return translated.format(**values) if values else translated
        except (KeyError, ValueError, IndexError):
            return source.format(**values) if values else source


LANGUAGE = RunnerLanguage()


def database_file(values):
    """The SQLite database named by .env (or the default), resolved against the project."""
    path = Path(values.get('GRAVEWRIGHT_DATABASE') or 'data/gravewright.sqlite3').expanduser()
    return (path if path.is_absolute() else ROOT / path).resolve()


def saved_preferences():
    """The installation name and language from Settings → General, read without starting Django.

    Before Settings holds them, an older .env (or what the Runner carried over
    from it) provides them; otherwise the defaults apply and the language is the
    one chosen in the launcher, or this computer's.
    """
    import sqlite3
    from contextlib import closing
    from dotenv import dotenv_values
    from config.env_cleanup import legacy

    try:
        env = dotenv_values(ROOT / '.env', interpolate=False)
    except (OSError, UnicodeError):
        env = {}
    database = database_file(env)
    name = locale = None
    if database.exists():
        try:
            with closing(sqlite3.connect(f'{database.as_uri()}?mode=ro', uri=True, timeout=1)) as connection:
                row = connection.execute('SELECT app_name, default_locale FROM '
                                         'gravewright_administration_hostsettings WHERE id = 1').fetchone()
            if row:
                name, locale = row[0] or None, row[1] or None
        except sqlite3.Error:
            pass

    def carried(key):
        try:
            value = legacy(database.parent / 'configuration.json', key)
        except OSError:
            value = None
        return value or (env.get(key) or '').strip() or None

    name = name or carried('APP_NAME') or 'Gravewright'
    locale = locale or carried('DEFAULT_LOCALE') or launcher_language() or system_language()
    return {'app_name': name, 'default_locale': locale}


def launcher_language():
    """The language saved in the launcher's settings, if someone chose one."""
    from scripts.launcher.languages import LANGUAGES
    try:
        value = json.loads((ROOT / 'data/launcher/settings.json').read_text(encoding='utf-8'))
        language = value.get('language')
    except (OSError, ValueError, AttributeError):
        return None
    return language if language in LANGUAGES else None


def system_language():
    """The installer language that matches this computer, or English."""
    import locale as system
    from scripts.launcher.languages import LANGUAGES
    name = (system.getlocale()[0] or os.environ.get('LANG', '') or '').replace('_', '-').lower()
    return next((item for item in LANGUAGES if item.lower().split('-')[0] == name.split('-')[0]), 'en')


def tr(source, **values):
    return LANGUAGE.text(source, **values)


class RunnerError(Exception):
    """An actionable startup failure safe to display in the launcher console."""

    def __init__(self, source, **values):
        super().__init__(tr(source, **values))


class OfflineError(RunnerError):
    """A download that failed because the publisher could not be reached."""


class HTTPSOnlyRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != 'https':
            raise RunnerError('The default marketplace redirected to an insecure address.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download_default_keys():
    try:
        opener = build_opener(ProxyHandler({}), HTTPSOnlyRedirects())
        with opener.open(Request(DEFAULT_MARKETPLACE_KEYS_URL, headers={
            'User-Agent': 'Gravewright-Runner/1',
        }), timeout=30) as response:
            raw = response.read(1024 * 1024 + 1)
    except RunnerError:
        raise
    except Exception as error:
        raise OfflineError('Could not download the default marketplace public keys.') from error
    if (len(raw) > 1024 * 1024
            or hashlib.sha256(raw).hexdigest() != DEFAULT_MARKETPLACE_KEYS_SHA256):
        raise RunnerError('The default marketplace key file failed its integrity check.')
    try:
        keys = json.loads(raw)
        if (not isinstance(keys, dict) or not keys
                or any(not isinstance(key_id, str) or not key_id
                       or not isinstance(value, str)
                       or len(base64.b64decode(value, validate=True)) != 32
                       for key_id, value in keys.items())):
            raise ValueError
    except (ValueError, TypeError):
        raise RunnerError('The default marketplace public keys are invalid.') from None
    return raw


def _write_private(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(path.name + f'.{secrets.token_hex(8)}.tmp')
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(raw)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _update_dotenv(path, values):
    try:
        original = path.read_text(encoding='utf-8')
    except FileNotFoundError:
        original = ''
    except (OSError, UnicodeError) as error:
        raise RunnerError('Could not read the Runner configuration at {path}.', path=path) from error
    remaining = dict(values)
    output = []
    for line in original.splitlines():
        name = line.split('=', 1)[0].strip() if '=' in line and not line.lstrip().startswith('#') else ''
        if name.startswith('export '):
            name = name[7:].strip()
        if name in values:
            if name in remaining:
                output.append(f'{name}={json.dumps(remaining.pop(name), ensure_ascii=False)}')
        else:
            output.append(line)
    if remaining:
        if output and output[-1]:
            output.append('')
        output.append('# Settings saved by Gravewright Runner.')
        output.extend(f'{name}={json.dumps(value, ensure_ascii=False)}'
                      for name, value in remaining.items())
    _write_private(path, ('\n'.join(output) + '\n').encode('utf-8'))


def configure_environment(directory, *, prompt=input):
    """Ask the installer's questions: the port goes to .env, name and language to Settings.

    Returns the installation name and language so the caller can save them once
    the database is ready.
    """
    from dotenv import dotenv_values
    from scripts.launcher.languages import LANGUAGES

    user = dotenv_values(ROOT / '.env', interpolate=False)
    values = {**dotenv_values(ROOT / '.env.example', interpolate=False), **user}
    saved = saved_preferences()
    LANGUAGE.configure(saved['default_locale'])
    current = {'APP_NAME': saved['app_name'], 'DEFAULT_LOCALE': saved['default_locale'],
               'GRAVEWRIGHT_PORT': values.get('GRAVEWRIGHT_PORT') or '3000'}
    fields = (
        ('APP_NAME', 'Table name', 'text'),
        ('DEFAULT_LOCALE', 'Language ({languages})', 'locale'),
        ('GRAVEWRIGHT_PORT', 'Port (1-65535)', 'port'),
    )
    print(tr('Configure: {config}\nEnter = keep current value. Ctrl+C = cancel.', config=ROOT / ".env"), flush=True)
    answers = {}
    # A language from another installed package stays valid when kept.
    accepted = {item.casefold(): item for item in (*LANGUAGES, current['DEFAULT_LOCALE'])}
    try:
        for key, label, kind in fields:
            details = {'languages': ', '.join(LANGUAGES)} if kind == 'locale' else {}
            while True:
                value = prompt(f'{tr(label, **details)} [{current[key]}]: ').strip() or current[key]
                if any(ord(char) < 32 for char in value):
                    print(tr('Invalid value.'), flush=True)
                    continue
                if kind == 'port':
                    try:
                        number = int(value)
                    except ValueError:
                        number = 0
                    if not 1 <= number <= 65535:
                        print(tr('Use 1-65535.'), flush=True)
                        continue
                    value = str(number)
                elif kind == 'locale':
                    value = accepted.get(value.casefold())
                    if value is None:
                        print(tr('Use {languages}.', languages=' / '.join(LANGUAGES)), flush=True)
                        continue
                elif not value:
                    print(tr('Enter a value.'), flush=True)
                    continue
                elif len(value) > 80:
                    print(tr('Use at most 80 characters.'), flush=True)
                    continue
                answers[key] = value
                if kind == 'locale':
                    LANGUAGE.configure(value)
                break
    except (EOFError, KeyboardInterrupt):
        raise RunnerError('Configuration cancelled; answers were not saved. '
                          'Run interactively to configure, or use --check for unattended checks.') from None
    _update_dotenv(ROOT / '.env', {'GRAVEWRIGHT_PORT': answers['GRAVEWRIGHT_PORT']})
    print(tr('Configuration saved.'), flush=True)
    return {'app_name': answers['APP_NAME'], 'default_locale': answers['DEFAULT_LOCALE']}


def marketplace_directory(directory):
    """Keep a project's catalog choice separate from other local installations."""
    identity = os.path.normcase(str(ROOT.resolve()))
    return directory / 'marketplace' / hashlib.sha256(identity.encode('utf-8')).hexdigest()


def project_marketplace_keys(configured, directory):
    """Ignore obsolete managed stores outside this project, preserving custom ones.

    Recognize the Runner's own generated path without opening it. A new project
    must not import another installation's trust store or state from a profile.
    """
    if not configured:
        return ''
    path = Path(configured).expanduser()
    path = (path if path.is_absolute() else ROOT / path).resolve()
    parts = path.parts
    if (len(parts) >= 3 and parts[-3] == 'marketplace'
            and parts[-1] == 'trusted-keys.json' and len(parts[-2]) == 64
            and all(char in '0123456789abcdef' for char in parts[-2])
            and not path.is_relative_to(ROOT.resolve())
            and not path.is_relative_to(marketplace_directory(directory).resolve())):
        return ''
    return configured


def official_marketplace_keys(directory, raw, configured=''):
    """Add the pinned keys without overwriting a custom trust-store file."""
    configured = project_marketplace_keys(configured, directory)
    official = json.loads(raw)
    keys = {}
    if configured:
        key_path = Path(configured).expanduser()
        if not key_path.is_absolute():
            key_path = ROOT / key_path
        try:
            keys = json.loads(key_path.read_text(encoding='utf-8'))
            if (not isinstance(keys, dict)
                    or any(not isinstance(name, str) or not name
                           or not isinstance(value, str)
                           or len(base64.b64decode(value, validate=True)) != 32
                           for name, value in keys.items())):
                raise ValueError
        except (OSError, UnicodeError, ValueError, TypeError) as error:
            raise RunnerError('The configured marketplace public keys could not be read or are invalid.') from error
        if any(name in keys and keys[name] != value for name, value in official.items()):
            raise RunnerError('The official marketplace signing key conflicts with the configured trust store.')
        if all(keys.get(name) == value for name, value in official.items()):
            return key_path
    key_path = marketplace_directory(directory) / 'trusted-keys.json'
    _write_private(key_path, json.dumps({**keys, **official}).encode('utf-8') if configured else raw)
    return key_path


def install_default_marketplace(directory, download=None):
    """Install the pinned official key file and persist the catalog settings."""
    raw = (download or _download_default_keys)()
    key_path = official_marketplace_keys(
        directory, raw, os.environ.get('GRAVEWRIGHT_MARKETPLACE_KEYS_FILE', '').strip(),
    )
    values = {
        'GRAVEWRIGHT_MARKETPLACE_URL': DEFAULT_MARKETPLACE_URL,
        'GRAVEWRIGHT_MARKETPLACE_KEYS_FILE': key_path.as_posix(),
    }
    _update_dotenv(ROOT / '.env', values)
    os.environ.update(values)
    _write_private(marketplace_directory(directory) / DEFAULT_MARKETPLACE_CHOICE, b'installed\n')
    return {**values, 'keyPath': str(key_path)}


def _cached_default_keys(path):
    """Return a valid local trust store only when it contains the pinned keys."""
    path = Path(path).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    try:
        raw = path.read_bytes()
        keys = json.loads(raw)
        if (not isinstance(keys, dict)
                or any(not isinstance(name, str) or not name
                       or not isinstance(value, str)
                       or len(base64.b64decode(value, validate=True)) != 32
                       for name, value in keys.items())
                or any(keys.get(name) != value for name, value in DEFAULT_MARKETPLACE_PUBLIC_KEYS.items())):
            return None
    except (OSError, UnicodeError, ValueError, TypeError):
        return None
    return raw


def ensure_default_marketplace(directory, download=None):
    """Configure the official catalog automatically, preserving custom catalogs.

    Previously declined choices do not disable the installer's default. Existing
    official configuration with validated local keys needs no network or writes.
    """
    catalog = os.environ.get('GRAVEWRIGHT_MARKETPLACE_URL', '').strip()
    if catalog and catalog != DEFAULT_MARKETPLACE_URL:
        return False
    configured = project_marketplace_keys(os.environ.get('GRAVEWRIGHT_MARKETPLACE_KEYS_FILE', '').strip(), directory)
    raw = _cached_default_keys(configured or marketplace_directory(directory) / 'trusted-keys.json')
    if catalog and configured and raw is not None:
        return False
    result = install_default_marketplace(
        directory, download=(lambda: raw) if raw is not None else download,
    )
    print(tr('Default marketplace installed. Public keys: {path}', path=result["keyPath"]), flush=True)
    return True


def configure_marketplace(directory):
    """Without a connection, installation continues; Settings can configure it later."""
    try:
        ensure_default_marketplace(directory)
    except OfflineError:
        print(tr('No connection. The marketplace was not configured.'), flush=True)


def data_directory(value=None):
    """Keep default state in this extracted project's data folder on every OS.

    Explicit overrides are supported; relative ones always use the project root.
    Never inspect or import another installation's AppData/Home state.
    """
    path = Path(value).expanduser() if value else Path('data')
    directory = (path if path.is_absolute() else ROOT / path).resolve()
    if directory == ROOT.resolve():
        raise RunnerError('The data directory must be separate from the project root.')
    return directory


def complete_configuration(config, user, defaults):
    """Fill missing settings from the example without changing saved values."""
    if all(user.get(key) is not None for key in defaults):
        return
    from config.size_limits import migrate_sizes
    user = migrate_sizes(user)
    template = (ROOT / '.env.example').read_text(encoding='utf-8')
    original = config.read_text(encoding='utf-8')
    values = {**defaults, **{key: value for key, value in user.items() if value is not None}}
    output, written = [], set()
    for line in template.splitlines():
        assignment = line.strip()
        if assignment.startswith('# DJANGO_SECRET_KEY='):
            assignment = assignment[2:]
        name = assignment.split('=', 1)[0].strip() if '=' in assignment else ''
        if not assignment.startswith('#') and name in values:
            output.append(f'{name}={json.dumps(values[name], ensure_ascii=False)}')
            written.add(name)
        else:
            output.append(line)
    extra = {key: value for key, value in values.items() if key not in written}
    comments = [line for line in original.splitlines()
                if line.lstrip().startswith('#') and line not in template.splitlines()]
    if extra or comments:
        output.extend(['', *comments])
        output.extend(f'{key}={json.dumps(value, ensure_ascii=False)}' for key, value in extra.items())
    _write_private(config, ('\n'.join(output) + '\n').encode('utf-8'))


@contextmanager
def instance_lock(directory):
    """Hold an OS lock through migrations and server lifetime; crashes release it.

    Keep the lock file after exit: unlinking a locked file can let a second
    process lock a different inode and enter the same database concurrently.
    """
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (directory / 'runner.lock').open('a+b') as handle:
        handle.seek(0, os.SEEK_END)
        if not handle.tell():
            handle.write(b'\0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RunnerError('Gravewright Runner is already using this data directory. '
                              'Close the other Runner before starting again.') from error
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def prepare_environment(directory, port_override=None):
    """Load project configuration and resolve storage relative to the project.

    Inherited application settings are replaced by the project configuration.
    An older .env is shrunk first: values that moved to Settings are copied into
    the configuration file beside the database and lines that no longer apply
    are dropped (config/env_cleanup.py). Values are literal; ${...} does not
    interpolate secrets, and existing configuration is preserved.
    """
    sys.path.insert(0, str(ROOT))
    from dotenv import dotenv_values
    from config.env_cleanup import DEFAULTS as SERVER_DEFAULTS, slim
    from config.options import ENV_NAMES, RETIRED

    config = ROOT / '.env'
    if not config.exists():
        content = f'DJANGO_SECRET_KEY={secrets.token_urlsafe(64)}\n'
        descriptor = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(content.encode('utf-8'))
    try:
        # Settings are kept beside the database, where the server reads them.
        settings_file = database_file(dotenv_values(config, interpolate=False)).parent / 'configuration.json'
        removed = slim(config, settings_file, ROOT / '.env.example')
    except OSError as error:
        raise RunnerError('Could not update the configuration at {config}: {error}', config=config, error=error) from error
    if removed:
        print(tr('Settings moved from .env into the VTT: {names}', names=', '.join(removed)), flush=True)

    defaults = {key: value for key, value in
                dotenv_values(ROOT / '.env.example', interpolate=False).items()
                if value is not None}
    user = dotenv_values(config, interpolate=False)
    # The slim template, plus lines Settings could not convert (in either size
    # spelling) and customized server paths; the server still honours those.
    allowed = (set(defaults) | set(ENV_NAMES) | set(ENV_NAMES.values()) | set(SERVER_DEFAULTS)
               | {'DJANGO_SECRET_KEY'})
    values = {**defaults, **{key: value for key, value in user.items()
                           if key in allowed and value is not None}}
    LANGUAGE.from_project()
    secret = user.get('DJANGO_SECRET_KEY', '')
    if not secret or len(secret) < 50 or secret.startswith('django-insecure-'):
        raise RunnerError('Set a private DJANGO_SECRET_KEY of at least 50 characters in {config}.', config=config)
    try:
        port = int(port_override if port_override is not None else values['GRAVEWRIGHT_PORT'])
        if not 1 <= port <= 65535:
            raise ValueError
    except (TypeError, ValueError):
        raise RunnerError('GRAVEWRIGHT_PORT must be a number from 1 to 65535.') from None
    complete_configuration(config, user, defaults)
    def storage(name, fallback):
        path = Path(values.get(name) or fallback).expanduser()
        return str((path if path.is_absolute() else ROOT / path).resolve())

    database = storage('GRAVEWRIGHT_DATABASE', 'data/gravewright.sqlite3')
    media = storage('GRAVEWRIGHT_MEDIA_ROOT', 'data/media')
    modules = storage('GRAVEWRIGHT_MODULES_ROOT', str(Path(media) / 'modules'))

    # Generated POSIX launchers retain the installer's private native toolchain
    # for source-only dependencies during future supervised environment builds.
    build_tools = os.environ.get('GRAVEWRIGHT_BUILD_TOOLS_PATH') if os.name != 'nt' else None
    tools_root = os.environ.get('GRAVEWRIGHT_RUNNER_ROOT') or 'data/runner'
    # Purge inherited application settings, including undocumented Runner internals.
    for name in tuple(os.environ):
        if name.startswith(('DJANGO_', 'GRAVEWRIGHT_')) or name in allowed or name in RETIRED:
            del os.environ[name]
    os.environ.update(values)
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(ROOT, tools_root=tools_root)
    if build_tools:
        os.environ['GRAVEWRIGHT_BUILD_TOOLS_PATH'] = build_tools
    os.environ.update(
        DJANGO_SETTINGS_MODULE='config.runner', DJANGO_DEBUG='false',
        DJANGO_SECRET_KEY=secret,
        GRAVEWRIGHT_PORT=str(port),
        GRAVEWRIGHT_REDIS_URL='',
        GRAVEWRIGHT_DATABASE=database,
        GRAVEWRIGHT_MEDIA_ROOT=media,
        GRAVEWRIGHT_MODULES_ROOT=modules,
        GRAVEWRIGHT_RUNNER_DATA=str(directory),
        GRAVEWRIGHT_RUNNER_TOKEN=secrets.token_urlsafe(32),
        PYTHONUTF8='1',
    )
    # The initial choice is explicit in Windows; source assets are UTF-8 too.
    return port


def check_port(port):
    """Fail before changing the database if the requested endpoint is occupied."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Match Daphne on POSIX: a stopped listener's TIME_WAIT connections
            # must not prevent restarting; an active listener still owns its port.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(('0.0.0.0', port))
        except OSError as error:
            raise RunnerError('Port {port} is unavailable. Close the program using it or change GRAVEWRIGHT_PORT in the Runner configuration.', port=port) from error


def configure_logging(directory):
    log_dir = directory / 'logs'
    log_dir.mkdir(exist_ok=True)
    handler = RotatingFileHandler(log_dir / 'runner.log', maxBytes=2 * 1024 * 1024,
                                  backupCount=3, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s: %(message)s'))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    return log_dir / 'runner.log'


def ensure_translation(directory):
    """Provide the installation's language through the official signed Translator.

    A language already offered by an installed package needs no network. The
    application works in English without a package, so a failed download only
    prints one line; the next start tries again.
    """
    from scripts.launcher.languages import LANGUAGES
    locale = LANGUAGE.locale
    if locale == 'en':
        return
    from gravewright.modules.models import Package
    from gravewright.modules.packages import ModuleFailure, compatible, host

    rows = Package.objects.filter(revoked=False).exclude(locale_catalogs={}).order_by('-pk')
    row = next((row for row in rows if locale in row.locale_catalogs
                and compatible(row.manifest['sdk']['requires'])), None)
    if row:
        if row.module_id == TRANSLATOR:
            try:
                host().verify_installed(row)
            except (ModuleFailure, OSError, ValueError, KeyError, TypeError) as error:
                raise RunnerError('The installed Translator is damaged.') from error
        return
    if locale not in LANGUAGES:
        return
    print(tr('Installing Translator…'), flush=True)
    try:
        row = install_translator(directory, locale)
    except (RunnerError, ModuleFailure, OSError, ValueError, KeyError, TypeError) as error:
        LOGGER.warning('Translator was not installed', exc_info=True)
        offline = isinstance(error, OfflineError) or getattr(error, 'code', '') == 'unavailable'
        print(tr('No connection. Continuing in English.' if offline
                 else 'Translator was not installed. Continuing in English.'), flush=True)
        return
    print(tr('Translator {version} installed.', version=row.version), flush=True)


def install_translator(directory, locale):
    """Install the newest compatible official Translator after verifying its signature."""
    from django.conf import settings
    from gravewright.modules.models import Package
    from gravewright.modules.packages import MAX_ARCHIVE, ModulePackages, compatible, host
    from gravewright.modules.views import download
    from gravewright.administration.release_metadata import version_key

    raw_keys = _download_default_keys()
    key_path = official_marketplace_keys(directory, raw_keys, settings.GRAVEWRIGHT_MARKETPLACE_KEYS_FILE)
    engine = ModulePackages(host().directory, json.loads(raw_keys))
    records = json.loads(download(DEFAULT_MARKETPLACE_URL, 2 * 1024 * 1024))
    if not isinstance(records, list) or len(records) > 5000:
        raise ValueError('Invalid official catalog')
    candidates = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError('Invalid official catalog record')
        if record.get('id') == TRANSLATOR:
            engine.verify(record, require_compatible=False)
            if record.get('status') != 'revoked' and compatible(record['sdk']):
                candidates.append(record)
    if not candidates:
        raise ValueError('The official catalog has no compatible Translator release')
    record = max(candidates, key=lambda item: version_key(item['version']))
    manifest = engine.install(record, download(record['download'], MAX_ARCHIVE))
    row = Package.objects.get(module_id=manifest['id'], version=manifest['version'])
    if locale not in row.locale_catalogs:
        raise ValueError(f'The official Translator does not contain {locale}')
    marketplace = {'GRAVEWRIGHT_MARKETPLACE_KEYS_FILE': key_path.as_posix()}
    _update_dotenv(ROOT / '.env', marketplace)
    os.environ.update(marketplace)
    for key, value in marketplace.items():
        setattr(settings, key, value)
    row.global_enabled = True
    row.save(update_fields=['global_enabled'])
    return row


def keep_launcher_language():
    """A new installation opens in the language chosen in the launcher.

    Once an account exists, Settings → General alone decides it.
    """
    language = launcher_language()
    if not language:
        return
    from gravewright.accounts.models import User
    from gravewright.administration.models import HostSettings
    if User.objects.exists():
        return
    row, _ = HostSettings.objects.get_or_create(pk=1)
    if row.default_locale != language:
        row.default_locale = language
        row.save(update_fields=['default_locale'])
        LANGUAGE.configure(language)


def prepare_application(directory):
    """Run checks and migrations, and collect only public static assets locally."""
    import django
    from django.core.management import call_command

    Path(os.environ['GRAVEWRIGHT_DATABASE']).parent.mkdir(parents=True, exist_ok=True)
    Path(os.environ['GRAVEWRIGHT_MEDIA_ROOT']).mkdir(parents=True, exist_ok=True)
    for name in ('compendiums', 'staticfiles'):
        (directory / name).mkdir(exist_ok=True)
    django.setup()
    call_command('check', verbosity=0)
    print(tr('Preparing the database and application files...'), flush=True)
    call_command('migrate', interactive=False, verbosity=0)
    keep_launcher_language()
    ensure_translation(directory)
    LANGUAGE.load_translator()
    call_command('collectstatic', interactive=False, verbosity=0)


def prepare_supervised_application(supervisor, directory):
    """Prepare in the active interpreter while the parent holds the data lock.

    Activated Django packages can have dependencies installed only in the
    updater's environment. Importing Django applications in this base Runner
    would fail before the supervisor could select that environment.
    """
    preparation = (
        'from pathlib import Path\n'
        'import sys\n'
        'from scripts.gravewright_runner import LANGUAGE, prepare_application\n'
        'LANGUAGE.from_project()\n'
        'prepare_application(Path(sys.argv[1]))\n'
    )
    supervisor.command(supervisor.active, supervisor.python(supervisor.active),
                       '-X', 'utf8', '-c', preparation, str(directory))


def check_updates(directory):
    """Analyse a new release for the launcher, beside a running VTT or without it.

    It only reads the installation, so it does not take the data lock. The
    interpreter is the one the updater selected, which has every dependency.
    """
    import subprocess
    port = prepare_environment(directory, None)
    from scripts.update_supervisor import Supervisor
    state = directory / 'updates'
    supervisor = Supervisor(ROOT, state, os.environ['GRAVEWRIGHT_DATABASE'],
                            os.environ['GRAVEWRIGHT_MEDIA_ROOT'], '127.0.0.1', port)
    try:
        supervisor.command(supervisor.active, supervisor.python(supervisor.active),
                           '-X', 'utf8', 'manage.py', 'check_updates', timeout=180)
    except (OSError, subprocess.SubprocessError):
        print(tr('Could not check for updates. See {log}', log=state / 'update.log'), file=sys.stderr, flush=True)
        return 1
    return 0


def finish_asyncio(loop):
    """Finish remaining HTTP middleware work before interpreter thread shutdown.

    Daphne stops its reactor after cancelling application tasks. Django's
    sync/async middleware bridges can still own child tasks and worker threads;
    those threads need the event loop alive to finish their cancellation. Use
    the same draining order as asyncio.Runner before releasing the data lock.
    """
    import asyncio

    pending = asyncio.all_tasks(loop)
    for task in pending:
        task.cancel()
    if pending:
        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
    loop.run_until_complete(loop.shutdown_asyncgens())
    loop.run_until_complete(loop.shutdown_default_executor())
    loop.close()


def serve(port, open_browser=True):
    """Run Daphne in this process; closing the Runner cannot orphan a server."""
    from daphne.server import Server
    from twisted.internet import reactor
    from config.runner_asgi import application

    url = f'http://127.0.0.1:{port}'
    token = os.environ['GRAVEWRIGHT_RUNNER_TOKEN']
    stopped = threading.Event()
    ready = threading.Event()
    server = Server(application, endpoints=[f'tcp:port={port}:interface=127.0.0.1'],
                    signal_handlers=True, verbosity=1)

    def wait_ready():
        # Bypass system HTTP proxies for this loopback-only readiness request.
        opener = build_opener(ProxyHandler({}))
        deadline = time.monotonic() + 60
        while not stopped.is_set() and time.monotonic() < deadline:
            try:
                with opener.open(url + '/__gravewright_runner__/ready', timeout=1) as response:
                    if response.status == 200 and json.loads(response.read(4096)) == {'runner': token}:
                        ready.set()
                        print(tr('Gravewright is ready: {url}', url=url), flush=True)
                        print(tr('Keep this window open. Press Ctrl+C to stop the Runner.'), flush=True)
                        if open_browser:
                            try:
                                if not webbrowser.open(url):
                                    print(tr('Open the address above in your browser.'), flush=True)
                            except Exception:
                                LOGGER.exception('Could not open the default browser')
                                print(tr('Open the address above in your browser.'), flush=True)
                        return
            except (OSError, ValueError):
                pass
            stopped.wait(0.2)
        if not stopped.is_set():
            LOGGER.error('Server readiness timed out')
            reactor.callFromThread(server.stop)

    watcher = threading.Thread(target=wait_ready, name='runner-readiness', daemon=True)
    watcher.start()
    # Windows automation can send Ctrl+Break to the Runner's process group.
    # Treat it like Ctrl+C so active WebSockets and SQLite connections close.
    import signal
    previous_break = None
    if hasattr(signal, 'SIGBREAK'):
        previous_break = signal.signal(signal.SIGBREAK, lambda *_: reactor.callFromThread(server.stop))
    try:
        server.run()
    finally:
        stopped.set()
        watcher.join(timeout=2)
        if previous_break is not None:
            signal.signal(signal.SIGBREAK, previous_break)
        finish_asyncio(reactor._asyncioEventloop)
    if not ready.is_set():
        raise RunnerError('The server could not start. Check the Runner log for details.')


def main(argv=None):
    # Direct script execution exposes scripts/, but preferences import config/
    # before prepare_environment runs. Resolve imports from this installation.
    sys.path.insert(0, str(ROOT))
    try:
        LANGUAGE.from_project()
    except RunnerError:
        LANGUAGE.configure('en')
    parser = argparse.ArgumentParser(description=tr('Gravewright Runner: install data and run locally.'),
                                     allow_abbrev=False)
    parser.add_argument('--data-dir', help=tr('Override the persistent user-data directory.'))
    parser.add_argument('--port', type=int, help=tr('Use this port for this run without editing configuration.'))
    parser.add_argument('--no-browser', action='store_true', help=tr('Print the address without opening a browser.'))
    parser.add_argument('--launcher-session', help=argparse.SUPPRESS)
    parser.add_argument('--configure-marketplace', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--check', action='store_true', help=tr('Prepare and check the installation, then exit.'))
    parser.add_argument('--check-updates', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--configure-default-marketplace', action='store_true',
                        help=tr('Ask personal settings and configure the official marketplace automatically, then exit.'))
    args = parser.parse_args(argv)
    log_path = None
    from scripts.launcher_protocol import LauncherSession
    launcher_session = LauncherSession(args.launcher_session)
    try:
        directory = data_directory(args.data_dir)
        if args.check_updates:
            return check_updates(directory)
        with instance_lock(directory):
            port = prepare_environment(directory, args.port)
            if args.configure_marketplace:
                configure_marketplace(directory)
            if not args.check and args.configure_default_marketplace:
                answers = configure_environment(directory)
                port = prepare_environment(directory, args.port)
                # prepare_environment reads the saved language; the new answer is saved below.
                LANGUAGE.configure(answers['default_locale'])
                configure_marketplace(directory)
                prepare_application(directory)
                from gravewright.administration.models import HostSettings
                HostSettings.objects.update_or_create(pk=1, defaults=answers)
                return 0
            if not args.check:
                check_port(port)
            log_path = configure_logging(directory)
            from gravewright.version import release_label
            LOGGER.info('Starting Gravewright Runner - %s', release_label())
            print(tr('Gravewright Runner - {version}\nConfig: {config}\n'
                     'Database: {database}\nMedia: {media}\n'
                     'Runner state: {directory}\nLog: {log}',
                     version=release_label(), config=ROOT / '.env',
                     database=os.environ['GRAVEWRIGHT_DATABASE'],
                     media=os.environ['GRAVEWRIGHT_MEDIA_ROOT'],
                     directory=directory, log=log_path), flush=True)
            from scripts.update_supervisor import Supervisor
            state = directory / 'updates'
            def ready():
                url = f'http://127.0.0.1:{port}'
                launcher_session.ready(url)
                print(tr('Gravewright is ready: {url}', url=url), flush=True)
                if not args.launcher_session:
                    print(tr('Keep this window open. Press Ctrl+C to stop the Runner.'), flush=True)
                if not args.no_browser:
                    webbrowser.open(url)
            supervisor = Supervisor(ROOT, state, os.environ['GRAVEWRIGHT_DATABASE'], os.environ['GRAVEWRIGHT_MEDIA_ROOT'],
                                    '127.0.0.1', port, on_ready=ready)
            if not (state / 'transaction.json').exists():
                prepare_supervised_application(supervisor, directory)
            if args.check:
                supervisor.recover()
                supervisor.command(supervisor.active, supervisor.python(supervisor.active), 'manage.py', 'check')
                print(tr('Gravewright Runner checks passed.'), flush=True)
            else:
                import signal
                def stop_runner(*_):
                    raise KeyboardInterrupt
                signal.signal(signal.SIGTERM, stop_runner)
                if hasattr(signal, 'SIGHUP'):
                    # Closing the terminal must also drain the separately
                    # supervised server, rather than leave it running orphaned.
                    signal.signal(signal.SIGHUP, stop_runner)
                if hasattr(signal, 'SIGBREAK'):
                    signal.signal(signal.SIGBREAK, stop_runner)
                launcher_session.start()
                try:
                    supervisor.run()
                finally:
                    launcher_session.close()
                print(tr('Gravewright Runner stopped.'), flush=True)
        return 0
    except KeyboardInterrupt:
        print(tr('\nGravewright Runner stopped.'), flush=True)
        return 0
    except RunnerError as error:
        print(tr('Gravewright Runner: {error}', error=error), file=sys.stderr, flush=True)
        return 1
    except Exception:
        if log_path:
            LOGGER.exception('Runner startup failed')
            print(tr('Gravewright Runner could not start. See {log}', log=log_path), file=sys.stderr, flush=True)
        else:
            print(tr('Gravewright Runner could not prepare its configuration. Check the data-directory permissions and installed dependencies.'), file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
