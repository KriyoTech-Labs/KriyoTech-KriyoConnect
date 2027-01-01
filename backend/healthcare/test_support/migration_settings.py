"""Real migration replay against an explicitly disposable local SQLite database."""
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from .browser_settings import *  # noqa: F401,F403

_database = Path(DATABASES["default"]["NAME"]).resolve()
_runtime = Path(__file__).resolve().parents[3] / ".dev-runtime"
if not _database.is_relative_to(_runtime.resolve()) or not _database.parent.name.startswith("hospital-migrations-") or _database.name != "schema.sqlite3":
    raise ImproperlyConfigured("Migration replay requires .dev-runtime/hospital-migrations-<unique id>/schema.sqlite3.")
MIGRATION_MODULES = {}
