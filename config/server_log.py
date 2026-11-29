"""Logging for the Runner's supervised server process (scripts/managed_server.py).

Without a logging configuration, Python writes warnings to the console only, without
a time, and Django drops HTTP 500 tracebacks when DEBUG is off. The server instead
writes warnings and errors with timestamps to the console and to a rotating
``server.log`` beside the Runner's own ``runner.log`` inside the installation.
Client errors (4xx) stay out of the log; server errors keep their traceback.
"""

from pathlib import Path

FORMAT = '%(asctime)s %(levelname)s %(name)s: %(message)s'
MAX_BYTES = 5 * 1024 * 1024
BACKUPS = 3


def configuration(path):
    """A Django LOGGING dictionary that appends to ``path`` (created if needed).

    A directory that cannot be created or written fails server startup with the
    path in the error, rather than losing diagnostics silently.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return {
        'version': 1,
        'disable_existing_loggers': False,
        'formatters': {'timestamped': {'format': FORMAT}},
        'handlers': {
            'console': {'class': 'logging.StreamHandler', 'level': 'WARNING',
                        'formatter': 'timestamped'},
            'file': {'class': 'logging.handlers.RotatingFileHandler', 'level': 'WARNING',
                     'formatter': 'timestamped', 'filename': str(path), 'maxBytes': MAX_BYTES,
                     'backupCount': BACKUPS, 'encoding': 'utf-8'},
        },
        'root': {'handlers': ['console', 'file'], 'level': 'WARNING'},
        # Django reports each 4xx response as a warning; only server errors belong here.
        'loggers': {'django.request': {'level': 'ERROR'}},
    }
