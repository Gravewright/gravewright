"""Installation settings the owner edits in Settings, without a restart.

This catalog has no Django imports, so the Runner can read the key names. Each
option names the Django setting that holds its built-in default (see
config/settings.py and config/engine.py); gravewright/administration/configuration.py
stores the owner's values in the installation's configuration file and resolves
them at runtime. ``.env`` lines of these names from older installations still
apply until the owner saves Settings once; they are then reported as obsolete.
"""
from dataclasses import dataclass, field

MB = 1024 * 1024


@dataclass(frozen=True)
class Option:
    key: str                     # Django setting name read by the code
    group: str                   # Settings tab
    kind: str                    # bool, int, bytes (edited in MB), choice, quality or domains
    label: str
    help: str = ''
    minimum: int = 0
    maximum: int = 0
    choices: tuple = field(default=())
    unit: str = ''


GROUPS = ('tables', 'board', 'uploads', 'maps', 'builder', 'network', 'security', 'assistant', 'diagnostics')

OPTIONS = (
    # Tables and campaigns.
    Option('CAMPAIGN_JOIN_CODE_ENABLED', 'tables', 'bool', 'Join codes',
           'Players can join a table with a code.'),
    Option('JOIN_CODE_DEFAULT_EXPIRES_HOURS', 'tables', 'int', 'Default join code lifetime',
           'Used when the GM does not choose one.', 1, 8760, unit='h'),
    Option('JOIN_CODE_MAX_EXPIRES_HOURS', 'tables', 'int', 'Longest join code lifetime', '', 1, 8760, unit='h'),
    Option('JOIN_CODE_MAX_USES_LIMIT', 'tables', 'int', 'Most uses of one join code', '', 1, 100_000),
    Option('CAMPAIGN_SNAPSHOTS_ENABLED', 'tables', 'bool', 'Campaign snapshots',
           'GMs can save restorable copies of a campaign.'),
    Option('CAMPAIGN_SNAPSHOT_RETENTION', 'tables', 'int', 'Snapshots kept per campaign',
           'The oldest ones are removed when a new one is saved.', 1, 500),
    Option('ADMINISTRATIVE_AUDIT_RETENTION_DAYS', 'tables', 'int', 'Days of administrative history', '', 1, 3650,
           unit='days'),
    # Table and realtime.
    Option('TOKEN_CREATE_MANY_MAX', 'board', 'int', 'Tokens created at once', '', 1, 500),
    Option('TOKEN_SIGHT_ENABLED', 'board', 'bool', 'Keep unseen tokens on the server',
           'When off, tokens behind walls or in the dark reach every player\'s browser.'),
    Option('BOARD_MARKERS_MAX_PER_SCENE', 'board', 'int', 'Markers per scene', '', 1, 10_000),
    Option('BOARD_MEASUREMENTS_MAX_PER_USER', 'board', 'int', 'Saved measurements per player', '', 1, 1000),
    Option('WS_COMMANDS_PER_SECOND', 'board', 'int', 'Commands per second per connection',
           'Protects the server from a runaway browser.', 1, 1000),
    Option('WS_BURST_COMMANDS', 'board', 'int', 'Command burst per connection',
           'Commands allowed at once before the per-second rate applies.', 1, 5000),
    # Uploads.
    Option('JOURNAL_IMAGE_MAX_BYTES', 'uploads', 'bytes', 'Journal images', '', 1, 1024, unit='MB'),
    Option('JOURNAL_PDF_MAX_BYTES', 'uploads', 'bytes', 'Journal PDFs', '', 1, 2048, unit='MB'),
    Option('PDF_SYSTEM_UPLOAD_MAX_BYTES', 'uploads', 'bytes', 'Character sheet PDFs', '', 1, 1024, unit='MB'),
    Option('MAP_UPLOAD_MAX_BYTES', 'uploads', 'bytes', 'Map images', '', 1, 102_400, unit='MB'),
    # Maps.
    Option('GRAVEWRIGHT_MAP_MAX_PIXELS', 'maps', 'int', 'Largest map image',
           'Width times height, in pixels. Maps above 64 million pixels need libvips.', 1_000_000, 1_000_000_000,
           unit='px'),
    Option('GRAVEWRIGHT_MAP_TILER', 'maps', 'choice', 'Map preparation',
           'Automatic uses libvips when installed and Pillow otherwise.', choices=('auto', 'vips', 'pillow')),
    Option('GRAVEWRIGHT_MAP_TILE_QUALITY', 'maps', 'quality', 'Map tile quality',
           '0 keeps uploaded maps lossless; 1 to 100 compresses them.', 0, 100),
    Option('MAP_MAX_TILE_COUNT', 'maps', 'int', 'Most tiles per map', '', 1, 65_536),
    # Map Builder.
    Option('BUILDER_MAX_CELLS', 'builder', 'int', 'Map width and height',
           'The most cells on each side of a Map Builder project.', 50, 1000, unit='cells'),
    Option('BUILDER_MAX_PIXELS', 'builder', 'int', 'Generated scene size',
           'Width times height of the image a project generates; at most the largest map image.',
           1_000_000, 1_000_000_000, unit='px'),
    Option('BUILDER_MAX_OBJECTS', 'builder', 'int', 'Floors, walls, doors and objects per project', '', 500, 20_000),
    Option('BUILDER_MAX_NATIVE_OBJECTS', 'builder', 'int', 'Lights, effects and regions per project', '', 1000,
           50_000),
    Option('BUILDER_MAX_ASSETS', 'builder', 'int', 'Images per project', '', 64, 4096),
    Option('BUILDER_MAX_LAYERS', 'builder', 'int', 'Layers per project', '', 8, 256),
    Option('PROCEDURAL_MAX_OBJECTS', 'builder', 'int', 'Objects per procedural map',
           'At most the objects per project.', 500, 20_000),
    # Network.
    Option('NETWORK_ALLOWED_DOMAINS', 'network', 'domains', 'Only these addresses',
           'Domains or IP addresses that may open the VTT, one per line. Empty accepts any address, tunnels '
           'included. This computer (localhost) is always accepted.', 0, 64),
    # Security.
    Option('GRAVEWRIGHT_AUTH_MAX_ATTEMPTS', 'security', 'int', 'Sign-in attempts per address',
           'Players behind the same router share one address.', 3, 1000),
    Option('GRAVEWRIGHT_AUTH_WINDOW_SECONDS', 'security', 'int', 'Sign-in attempt window', '', 10, 86_400,
           unit='s'),
    # Assistant.
    Option('GRAVEWRIGHT_ASSISTANT_TIMEOUT_SECONDS', 'assistant', 'int', 'Time per assistant request',
           'A longer request is stopped; its finished changes are kept.', 10, 3600, unit='s'),
    # Diagnostics.
    Option('APP_DEBUG', 'diagnostics', 'bool', 'Table renderer diagnostics'),
    Option('GRAVEWRIGHT_ACTION_LOG_ENABLED', 'diagnostics', 'bool', 'Detailed action logging',
           'Records server actions and timings, including dice counts, without chat text or roll results. Enable only while diagnosing a problem.'),
    Option('GRAVEWRIGHT_REALTIME_SLOW_MS', 'diagnostics', 'int', 'Log slow realtime handlers',
           '0 turns the warning off.', 0, 60_000, unit='ms'),
    Option('GRAVEWRIGHT_DATABASE_SLOW_MS', 'diagnostics', 'int', 'Log slow database writes',
           '0 turns the warning off.', 0, 60_000, unit='ms'),
)
BY_KEY = {option.key: option for option in OPTIONS}

# .env spelling of each option (byte limits are written in MB).
ENV_NAMES = {option.key: option.key.removesuffix('_BYTES') + '_MB' if option.kind == 'bytes' else option.key
             for option in OPTIONS}
# Lines an older .env may hold that no longer do anything: the network is open by
# default, these features are always on and these limits are fixed. Settings lists
# them so the owner can delete them.
RETIRED = (
    'GRAVEWRIGHT_HOST', 'DJANGO_ALLOWED_HOSTS', 'GRAVEWRIGHT_PUBLIC_ORIGIN', 'GRAVEWRIGHT_ALLOW_TUNNELS',
    'TRUSTED_PROXIES', 'DJANGO_SECURE_COOKIES', 'APP_NAME', 'DEFAULT_LOCALE', 'PRIVACY_ENABLED',
    'CAMPAIGN_CLONE_ENABLED', 'ADMINISTRATIVE_AUDIT_ENABLED', 'TARGETED_HANDOUTS_ENABLED', 'CAMPAIGN_EXPORT_ENABLED',
    'COMMAND_PALETTE_ENABLED', 'LOBBY_READY_CHECK_ENABLED', 'DYNAMIC_LIGHTING_ENABLED',
    'JOIN_CODE_MIN_EXPIRES_HOURS', 'JOIN_CODE_REDEEM_MAX_ATTEMPTS', 'JOIN_CODE_REDEEM_WINDOW_SECONDS',
    'DATABASE_POOL_TIMEOUT', 'DATABASE_ECHO', 'DATABASE_JOURNAL_MODE', 'WS_MAX_MESSAGE_MB',
    'GRAVEWRIGHT_REALTIME_PROJECTION_CONCURRENCY', 'GRAVEWRIGHT_ASSISTANT_CLAUDE_COMMAND',
    'GRAVEWRIGHT_ASSISTANT_CODEX_COMMAND', 'GRAVEWRIGHT_ASSISTANT_COMMAND', 'GRAVEWRIGHT_ASSISTANT_MODEL', 'SCENE_VIEWPORT_MAX_WIDTH_CHUNKS', 'SCENE_VIEWPORT_MAX_HEIGHT_CHUNKS',
    'SCENE_VIEWPORT_MAX_AREA_CHUNKS', 'FOG_MAX_OPS_PER_COMMAND', 'FOG_MAX_POLYGON_POINTS', 'FOG_MAX_COORDINATE_ABS',
    'FOG_REQUIRE_EXPECTED_VERSION', 'GRAVEWRIGHT_MAP_PILLOW_MAX_PIXELS', 'MAP_IMAGE_MAX_WIDTH',
    'MAP_IMAGE_MAX_HEIGHT',
    # Django modules, no longer accepted.
    'GRAVEWRIGHT_DJANGO_MODULES_ROOT', 'GRAVEWRIGHT_SERVER_APPS', 'GRAVEWRIGHT_SERVER_APP_PATHS',
)
# What the .env still holds.
ENV_KEEPS = ('DJANGO_SECRET_KEY', 'GRAVEWRIGHT_PORT', 'GRAVEWRIGHT_MARKETPLACE_URL',
             'GRAVEWRIGHT_MARKETPLACE_KEYS_FILE', 'GRAVEWRIGHT_MCP_ENABLED', 'GRAVEWRIGHT_MCP_ALLOW_REMOTE',
             'GRAVEWRIGHT_ASSISTANT_CLI', 'GRAVEWRIGHT_COMFYUI_URL', 'GRAVEWRIGHT_COMFYUI_WORKFLOWS')
