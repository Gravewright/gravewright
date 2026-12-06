"""Local configuration: process variables take precedence over the project .env."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def load_environment(root=BASE_DIR):
    """Load optional .env defaults without expanding secrets or replacing exports."""
    load_dotenv(root / '.env', override=False, interpolate=False)


def env_bool(name, default=False):
    """Parse explicit boolean spellings; fail startup rather than accept a typo."""
    value = os.environ.get(name)
    if value is None:
        return default
    value = value.strip().lower()
    if value in {'1', 'true', 'yes', 'y', 'on'}:
        return True
    if value in {'0', 'false', 'no', 'n', 'off'}:
        return False
    raise ValueError(f'{name} must be a boolean.')


def env_path(name, default):
    """Expand ~ and resolve relative paths against BASE_DIR, not the shell cwd."""
    path = Path(os.environ.get(name, '').strip() or default).expanduser()
    return path if path.is_absolute() else BASE_DIR / path
