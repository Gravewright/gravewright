"""Single-process desktop profile.

The launcher supplies isolated environment values and holds the data-directory
lock. Network access follows config.settings: every interface, any address the
owner allows, same-origin pages and sockets. Direct hosting uses config.settings.
"""

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403


_data = os.environ.get('GRAVEWRIGHT_RUNNER_DATA', '')
if (not _data or not Path(_data).is_absolute() or DEBUG
        or GRAVEWRIGHT_REDIS_URL):
    raise ImproperlyConfigured('Start the local profile with Gravewright Runner.')

RUNNER_DATA = Path(_data).resolve()
RUNNER_TOKEN = os.environ.get('GRAVEWRIGHT_RUNNER_TOKEN', '')
if not RUNNER_TOKEN:
    raise ImproperlyConfigured('Gravewright Runner must supply a startup token.')

# Database and media paths come from the project .env through config.settings.
# Runner state and collected assets default to the same installation's data/.
# Do not introduce OS-profile defaults or import another installation's state.
if GRAVEWRIGHT_MODULES_ROOT is None:
    GRAVEWRIGHT_MODULES_ROOT = MEDIA_ROOT / 'modules'
STATIC_ROOT = RUNNER_DATA / 'staticfiles'
# The supervised server process logs warnings and errors with timestamps beside the
# Runner's runner.log. The Runner process itself and its management commands keep
# their own logging, so only scripts/managed_server.py sets this flag.
if os.environ.get('GRAVEWRIGHT_SERVER_PROCESS') == '1':
    from .server_log import configuration as _server_logging
    LOGGING = _server_logging(RUNNER_DATA / 'logs' / 'server.log')
GRAVEWRIGHT_CONTENT_ROOT = RUNNER_DATA / 'compendiums'
ROOT_URLCONF = 'config.runner_urls'
ASGI_APPLICATION = 'config.runner_asgi.application'
