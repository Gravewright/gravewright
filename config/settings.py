"""Compose Django, storage, authentication and realtime configuration.

Load literal .env defaults before validating engine limits in config.engine.
Process environment variables win. SQLite stores durable state; Channels uses
memory in development or the guarded local Runner and Redis for public hosting.
See docs/en/configuration.md and docs/en/deployment.md for server configuration.
"""

import os
import sys
from pathlib import Path

from config.environment import env_bool, env_path, load_environment, public_origin

# All relative configuration paths resolve against the source tree root.
BASE_DIR = Path(__file__).resolve().parent.parent
# The local Runner loads the project .env and enforces its local profile before
# importing Django. Do not load it again and override those prepared values.
_LOCAL_RUNNER = os.environ.get('DJANGO_SETTINGS_MODULE') == 'config.runner'
if not _LOCAL_RUNNER:
    load_environment()
from config.engine import configure
globals().update(configure())


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-local-gravewright-development-only')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env_bool('DJANGO_DEBUG', True)
if not DEBUG and SECRET_KEY.startswith('django-insecure-'):
    raise ValueError('Set DJANGO_SECRET_KEY when DJANGO_DEBUG=false.')

GRAVEWRIGHT_HOST = os.environ.get('GRAVEWRIGHT_HOST', '127.0.0.1').strip()
GRAVEWRIGHT_PORT = int(os.environ.get('GRAVEWRIGHT_PORT', '3000'))
if not GRAVEWRIGHT_HOST or not 1 <= GRAVEWRIGHT_PORT <= 65535:
    raise ValueError('Set GRAVEWRIGHT_HOST and a GRAVEWRIGHT_PORT between 1 and 65535.')
GRAVEWRIGHT_PUBLIC_ORIGIN, public_host = public_origin()
ALLOWED_HOSTS = [host.strip() for host in os.environ.get(
    'DJANGO_ALLOWED_HOSTS', '127.0.0.1,localhost,[::1]'
).split(',') if host.strip()]
if public_host and public_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(public_host)
CSRF_TRUSTED_ORIGINS = [GRAVEWRIGHT_PUBLIC_ORIGIN] if GRAVEWRIGHT_PUBLIC_ORIGIN else []


# Daphne supplies the ASGI-aware development server. Domain apps own their
# models, migrations and static assets; their labels are part of archive formats.

INSTALLED_APPS = [
    'daphne',
    'gravewright.items',
    'gravewright.audio',
    'gravewright.cards',
    'gravewright.combat',
    'gravewright.compendiums',

    'gravewright.administration',
    'gravewright.modules',
    'gravewright.realtime.apps.RealtimeConfig',
    'gravewright.chat.apps.ChatConfig',
    'gravewright.dice.apps.DiceConfig',
    'gravewright.journals.apps.JournalsConfig',
    'gravewright.maps.apps.MapsConfig',
    'gravewright.actors',
    'gravewright.tokens',
    'gravewright.pdf_system',
    'gravewright.accounts.apps.AccountsConfig',
    'gravewright.web.apps.WebConfig',
    'gravewright.campaigns.apps.CampaignsConfig',
    'gravewright.table.apps.TableConfig',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

# Trusted Python extensions are explicitly installed by the host operator.
# Marketplace Django apps are added below from the supervisor's registry.
GRAVEWRIGHT_SERVER_APP_PATHS = tuple(dict.fromkeys(
    value.strip() for value in os.environ.get('GRAVEWRIGHT_SERVER_APP_PATHS', '').split(os.pathsep)
    if value.strip()
))
for value in GRAVEWRIGHT_SERVER_APP_PATHS:
    app_path = Path(value).expanduser()
    app_path = (app_path if app_path.is_absolute() else BASE_DIR / app_path).resolve()
    if not app_path.is_dir():
        raise ValueError(f'GRAVEWRIGHT_SERVER_APP_PATHS directory does not exist: {app_path}')
    if str(app_path) not in sys.path:
        sys.path.append(str(app_path))
# Default in-checkout extension folders. The API folder keeps browser module
# sources; the Django folder is importable, so a trusted app dropped there only
# needs its package name in GRAVEWRIGHT_SERVER_APPS. Explicitly configured
# GRAVEWRIGHT_SERVER_APP_PATHS entries keep precedence over this default folder.
GRAVEWRIGHT_API_MODULES_ROOT = env_path('GRAVEWRIGHT_API_MODULES_ROOT', 'extensions/api').resolve()
GRAVEWRIGHT_DJANGO_MODULES_ROOT = env_path('GRAVEWRIGHT_DJANGO_MODULES_ROOT', 'extensions/django').resolve()
for _name, _root in (('GRAVEWRIGHT_API_MODULES_ROOT', GRAVEWRIGHT_API_MODULES_ROOT),
                     ('GRAVEWRIGHT_DJANGO_MODULES_ROOT', GRAVEWRIGHT_DJANGO_MODULES_ROOT)):
    # A deployment may delete the shipped folders; a configured one must exist.
    if not _root.is_dir() and os.environ.get(_name, '').strip():
        raise ValueError(f'{_name} directory does not exist: {_root}')
if GRAVEWRIGHT_DJANGO_MODULES_ROOT.is_dir() and str(GRAVEWRIGHT_DJANGO_MODULES_ROOT) not in sys.path:
    sys.path.append(str(GRAVEWRIGHT_DJANGO_MODULES_ROOT))
GRAVEWRIGHT_SERVER_APPS = tuple(dict.fromkeys(
    name.strip() for name in os.environ.get('GRAVEWRIGHT_SERVER_APPS', '').split(',')
    if name.strip()
))
INSTALLED_APPS += [name for name in GRAVEWRIGHT_SERVER_APPS if name not in INSTALLED_APPS]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'gravewright.accounts.middleware.AuthSecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'gravewright.campaigns.streamer.StreamerMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'NAME': 'jinja2',
        'BACKEND': 'django.template.backends.jinja2.Jinja2',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {'environment': 'config.jinja2.environment',
                    'context_processors':['gravewright.administration.preferences.template_context',
                                          'gravewright.web.localization.template_context']},
    },
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

DATABASES = {
    'default': {
        # Django's SQLite backend plus write-lock diagnostics (GRAVEWRIGHT_DATABASE_SLOW_MS).
        'ENGINE': 'config.db_sqlite3',
        'NAME': (':memory:' if os.environ.get('GRAVEWRIGHT_DATABASE') == ':memory:'
                 else env_path('GRAVEWRIGHT_DATABASE', 'data/gravewright.sqlite3')),
        # Every connection selects the journal mode; SQLite keeps WAL in the file, so
        # the -wal and -shm files beside it belong to the database (see deployment.md).
        'OPTIONS': {'timeout': DATABASE_POOL_TIMEOUT, 'transaction_mode': 'IMMEDIATE',
                    'init_command': f'PRAGMA journal_mode={DATABASE_JOURNAL_MODE.upper()}'},
        # File-backed SQLite exercises the same locking as development.
        'TEST': {'NAME': BASE_DIR / 'data' / 'test-gravewright.sqlite3'},
    }
}
# Removes WAL files left by an interrupted test run before the test database is created.
TEST_RUNNER = 'config.testing.TestRunner'


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

# VTT ownership is User.role; Django is_staff/is_superuser remain separate.
AUTH_USER_MODEL = 'gravewright_accounts.User'
AUTH_PASSWORD_VALIDATORS = [{
    'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    'OPTIONS': {'min_length': 12},
}]
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.ScryptPasswordHasher',
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
]
LOGIN_URL = '/login'
LOGIN_REDIRECT_URL = '/inside'
LOGOUT_REDIRECT_URL = '/login'
SESSION_ENGINE = 'django.contrib.sessions.backends.db'
SESSION_COOKIE_AGE = 12 * 60 * 60
SESSION_SAVE_EVERY_REQUEST = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Strict'
SESSION_COOKIE_SECURE = (GRAVEWRIGHT_PUBLIC_ORIGIN.startswith('https://')
                         or env_bool('DJANGO_SECURE_COOKIES', False))
SESSION_COOKIE_NAME = ('__Host-' if SESSION_COOKIE_SECURE else '') + 'gravewright-session'
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
CSRF_COOKIE_SAMESITE = 'Strict'
CSRF_COOKIE_NAME = ('__Host-' if CSRF_COOKIE_SECURE else '') + 'gravewright-csrf'
CSRF_HEADER_NAME = 'HTTP_X_CSRF_TOKEN'
CSRF_FAILURE_VIEW = 'gravewright.accounts.views.csrf_failure'
SECURE_HSTS_SECONDS = 31536000 if SESSION_COOKIE_SECURE else 0
SECURE_REFERRER_POLICY = 'no-referrer'
X_FRAME_OPTIONS = 'DENY'
GRAVEWRIGHT_AUTH_MAX_ATTEMPTS = int(os.environ.get('GRAVEWRIGHT_AUTH_MAX_ATTEMPTS', '30'))
GRAVEWRIGHT_AUTH_WINDOW_SECONDS = int(os.environ.get('GRAVEWRIGHT_AUTH_WINDOW_SECONDS', '300'))
if min(GRAVEWRIGHT_AUTH_MAX_ATTEMPTS, GRAVEWRIGHT_AUTH_WINDOW_SECONDS) < 1:
    raise ValueError('Authentication rate limits must be positive.')


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = DEFAULT_LOCALE

TIME_ZONE = 'America/Sao_Paulo'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
# Assets and installed module packages are private and served by guarded views.
# Never expose this directory as an unauthenticated /media/ static location.
MEDIA_ROOT = env_path('GRAVEWRIGHT_MEDIA_ROOT', 'data/media')
GRAVEWRIGHT_MODULES_ROOT = (
    env_path('GRAVEWRIGHT_MODULES_ROOT', '').resolve()
    if os.environ.get('GRAVEWRIGHT_MODULES_ROOT', '').strip() else None
)

from config.marketplace_apps import load_apps as _load_marketplace_apps
_marketplace_directory = GRAVEWRIGHT_MODULES_ROOT or Path(MEDIA_ROOT) / 'modules'
GRAVEWRIGHT_SERVER_APPS += tuple(_load_marketplace_apps(_marketplace_directory))
INSTALLED_APPS += [name for name in GRAVEWRIGHT_SERVER_APPS if name not in INSTALLED_APPS]
GRAVEWRIGHT_CONTENT_ROOT = env_path('GRAVEWRIGHT_CONTENT_ROOT', 'data/vtt/compendiums')
DATA_UPLOAD_MAX_MEMORY_SIZE = 8 * 1024 * 1024
GRAVEWRIGHT_MAP_MAX_PIXELS = int(os.environ.get('GRAVEWRIGHT_MAP_MAX_PIXELS', '64000000'))
GRAVEWRIGHT_MAP_PILLOW_MAX_PIXELS = int(os.environ.get('GRAVEWRIGHT_MAP_PILLOW_MAX_PIXELS', '64000000'))
if min(GRAVEWRIGHT_MAP_MAX_PIXELS, GRAVEWRIGHT_MAP_PILLOW_MAX_PIXELS) < 1:
    raise ValueError('Map pixel limits must be positive.')
GRAVEWRIGHT_MAP_TILER = os.environ.get('GRAVEWRIGHT_MAP_TILER', 'auto').strip().lower()
if GRAVEWRIGHT_MAP_TILER not in {'auto', 'vips', 'pillow'}:
    raise ValueError('GRAVEWRIGHT_MAP_TILER must be auto, vips or pillow.')
# Empty keeps lossless WebP map tiles; 1-100 encodes uploaded maps as lossy WebP.
_map_tile_quality = os.environ.get('GRAVEWRIGHT_MAP_TILE_QUALITY', '').strip()
try:
    GRAVEWRIGHT_MAP_TILE_QUALITY = int(_map_tile_quality) if _map_tile_quality else None
except ValueError:
    GRAVEWRIGHT_MAP_TILE_QUALITY = 0
if GRAVEWRIGHT_MAP_TILE_QUALITY is not None and not 1 <= GRAVEWRIGHT_MAP_TILE_QUALITY <= 100:
    raise ValueError('GRAVEWRIGHT_MAP_TILE_QUALITY must be empty or a whole number from 1 to 100.')


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}


# Memory delivery is limited to development and the guarded local Runner.
# config.runner validates the local profile; public hosting still requires Redis.
GRAVEWRIGHT_REDIS_URL = os.environ.get('GRAVEWRIGHT_REDIS_URL', '')
if GRAVEWRIGHT_REDIS_URL:
    CHANNEL_LAYERS = {'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {'hosts': [GRAVEWRIGHT_REDIS_URL]},
    }}
else:
    if not DEBUG and not _LOCAL_RUNNER:
        raise ValueError('Set GRAVEWRIGHT_REDIS_URL for realtime in production.')
    CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}
GRAVEWRIGHT_HEARTBEAT_SECONDS = 5
GRAVEWRIGHT_PRESENCE_TTL = 20
GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED = env_bool('GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED', True)

GRAVEWRIGHT_MARKETPLACE_URL = os.environ.get("GRAVEWRIGHT_MARKETPLACE_URL", "")
GRAVEWRIGHT_MARKETPLACE_KEYS_FILE = (
    str(env_path('GRAVEWRIGHT_MARKETPLACE_KEYS_FILE', ''))
    if os.environ.get('GRAVEWRIGHT_MARKETPLACE_KEYS_FILE', '').strip() else ''
)

if DATABASE_ECHO:
    LOGGING = {
        'version': 1, 'disable_existing_loggers': False,
        'handlers': {'sql_console': {'class': 'logging.StreamHandler'}},
        'loggers': {'django.db.backends': {'handlers': ['sql_console'], 'level': 'DEBUG', 'propagate': False}},
    }

# Django source releases; empty until this distribution publishes compatible artifacts.
GRAVEWRIGHT_RELEASES_REPOSITORY = os.environ.get("GRAVEWRIGHT_RELEASES_REPOSITORY", "Gravewright/gravewright")
