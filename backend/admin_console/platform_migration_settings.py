"""Replay platform migrations only against an explicitly disposable local DB."""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from config.settings import *  # noqa: F403,F401

_path = Path(os.environ.get('PLATFORM_MIGRATION_DB', '')).resolve()
_runtime = Path(__file__).resolve().parents[2] / '.dev-runtime'
if (not _path.is_relative_to(_runtime.resolve())
        or not _path.parent.name.startswith('platform-migrations-')
        or _path.name != 'schema.sqlite3'):
    raise ImproperlyConfigured('Use .dev-runtime/platform-migrations-<unique-id>/schema.sqlite3 only.')

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(_path)}}
DATABASE_ROUTERS = []
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
SECRET_KEY = 'disposable-platform-migration-replay-only'
