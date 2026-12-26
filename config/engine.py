"""Engine configuration supported by the Django implementation."""
import os
from ipaddress import ip_network
from config.environment import env_bool
from config.size_limits import SIZE_DEFAULTS, size_bytes


def positive_int(name, default):
    value = int(os.environ.get(name, default))
    if value < 1:
        raise ValueError(f'{name} must be positive.')
    return value


# Proxies whose forwarded scheme and client address are trusted: this computer and
# private networks, where tunnel agents and reverse proxies (nginx, Caddy, Docker) run.
TRUSTED_PROXIES = ('127.0.0.0/8', '::1/128', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7')


def nonnegative_int(name, default):
    value = int(os.environ.get(name, default))
    if value < 0:
        raise ValueError(f'{name} must be nonnegative.')
    return value


def configure():
    """Built-in defaults of the engine settings.

    The values the owner edits in Settings (config/options.py) still accept a line
    of the same name from an older .env, until Settings is saved once. Everything
    else is fixed: these features are always on and these protocol bounds do not
    change per installation.
    """
    values = {name: env_bool(name, True) for name in ('CAMPAIGN_JOIN_CODE_ENABLED', 'CAMPAIGN_SNAPSHOTS_ENABLED',
                                                       'TOKEN_SIGHT_ENABLED')}
    values['APP_DEBUG'] = env_bool('APP_DEBUG', False)
    values['GRAVEWRIGHT_ACTION_LOG_ENABLED'] = env_bool('GRAVEWRIGHT_ACTION_LOG_ENABLED', False)
    values['GRAVEWRIGHT_REALTIME_SLOW_MS'] = nonnegative_int('GRAVEWRIGHT_REALTIME_SLOW_MS', 500)
    values['GRAVEWRIGHT_DATABASE_SLOW_MS'] = nonnegative_int('GRAVEWRIGHT_DATABASE_SLOW_MS', 250)
    editable = {
        'CAMPAIGN_SNAPSHOT_RETENTION': 20,
        'ADMINISTRATIVE_AUDIT_RETENTION_DAYS': 180,
        'JOIN_CODE_DEFAULT_EXPIRES_HOURS': 168,
        'JOIN_CODE_MAX_EXPIRES_HOURS': 720,
        'JOIN_CODE_MAX_USES_LIMIT': 1000,
        'WS_COMMANDS_PER_SECOND': 20,
        'WS_BURST_COMMANDS': 40,
        'TOKEN_CREATE_MANY_MAX': 50,
        'BOARD_MARKERS_MAX_PER_SCENE': 500,
        'BOARD_MEASUREMENTS_MAX_PER_USER': 50,
        'MAP_MAX_TILE_COUNT': 4096,
    }
    values.update({name: positive_int(name, default) for name, default in editable.items()})
    values.update({name: size_bytes(os.environ, name, default) for name, default in SIZE_DEFAULTS.items()})
    if not 1 <= values['JOIN_CODE_DEFAULT_EXPIRES_HOURS'] <= values['JOIN_CODE_MAX_EXPIRES_HOURS']:
        raise ValueError('The default join code lifetime cannot exceed the longest one.')
    values.update(
        # Always on.
        CAMPAIGN_CLONE_ENABLED=True, CAMPAIGN_EXPORT_ENABLED=True, TARGETED_HANDOUTS_ENABLED=True,
        ADMINISTRATIVE_AUDIT_ENABLED=True, COMMAND_PALETTE_ENABLED=True, LOBBY_READY_CHECK_ENABLED=True,
        DYNAMIC_LIGHTING_ENABLED=True, FOG_REQUIRE_EXPECTED_VERSION=True,
        # Fixed bounds of the protocol and of storage.
        JOIN_CODE_MIN_EXPIRES_HOURS=1, JOIN_CODE_REDEEM_MAX_ATTEMPTS=10, JOIN_CODE_REDEEM_WINDOW_SECONDS=600,
        WS_MAX_MESSAGE_BYTES=65536, GRAVEWRIGHT_REALTIME_PROJECTION_CONCURRENCY=2,
        SCENE_VIEWPORT_MAX_WIDTH_CHUNKS=16, SCENE_VIEWPORT_MAX_HEIGHT_CHUNKS=16, SCENE_VIEWPORT_MAX_AREA_CHUNKS=256,
        FOG_MAX_OPS_PER_COMMAND=64, FOG_MAX_POLYGON_POINTS=128, FOG_MAX_COORDINATE_ABS=100000,
        MAP_IMAGE_MAX_WIDTH=500000, MAP_IMAGE_MAX_HEIGHT=500000,
        DATABASE_POOL_TIMEOUT=30, DATABASE_ECHO=False,
        # WAL lets readers proceed while a writer commits.
        DATABASE_JOURNAL_MODE='wal',
        # The owner names the installation and picks its language in Settings; privacy has its own page.
        APP_NAME='Gravewright', DEFAULT_LOCALE='en', PRIVACY_ENABLED=False,
        TRUSTED_PROXIES=TRUSTED_PROXIES,
    )
    for network in values['TRUSTED_PROXIES']:
        ip_network(network, strict=False)
    return values
