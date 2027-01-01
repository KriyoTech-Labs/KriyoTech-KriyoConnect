from pathlib import Path
import os

from config.settings import *

# Patient API reads also append access audits inside transactions. Reserve the
# disposable SQLite writer before reads so parallel portal requests cannot
# deadlock while upgrading DEFERRED read transactions into audit writes.
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": os.environ["INSURANCE_BROWSER_DB"],
    "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"}}}
DATABASE_ROUTERS = []

class DisabledMigrations:
    def __contains__(self, app):
        return True

    def __getitem__(self, app):
        return None

MIGRATION_MODULES = DisabledMigrations()
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
SECRET_KEY = "isolated-insurance-browser-test-only-no-production-secrets"
LOG_LEVEL = "WARNING"
CONTRACTS_PRIVATE_ROOT = os.environ["INSURANCE_BROWSER_DB"] + ".private"


CLAIMS_PRIVATE_ROOT = os.environ["INSURANCE_BROWSER_DB"] + ".claims"
CLINICAL_PRIVATE_ROOT = os.environ["INSURANCE_BROWSER_DB"] + ".clinical"
STORAGE_BACKEND = "local"
MEDIA_ROOT = os.environ["INSURANCE_BROWSER_DB"] + ".media"
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
CELERY_TASK_ALWAYS_EAGER = False
ROOT_URLCONF = "healthcare.test_support.browser_urls"
