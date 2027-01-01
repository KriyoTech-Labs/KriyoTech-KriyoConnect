"""Guarded local-container settings; never accepts a normal DATABASE_URL."""
import json
import os
import re
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from config.settings import *  # noqa: F403,F401

_root = Path(__file__).resolve().parents[2] / '.dev-runtime'
_manifest = Path(os.environ.get('PLATFORM_PG_MANIFEST', '')).resolve()
if (not _manifest.is_relative_to(_root.resolve()) or _manifest.name != 'connection.json'
        or not re.fullmatch(r'platform-postgres-[a-f0-9]{32}', _manifest.parent.name)):
    raise ImproperlyConfigured('Use a freshly created .dev-runtime/platform-postgres-<uuid>/connection.json only.')
_data = json.loads(_manifest.read_text(encoding='utf-8-sig'))
_token = _manifest.parent.name.removeprefix('platform-postgres-')
if (_data.get('purpose') != 'isolated-platform-tests' or _data.get('container') != 'codex-platform-pg-'+_token
        or _data.get('database') != 'platform_test_'+_token[:12]
        or type(_data.get('port')) is not int or not 54000 <= _data['port'] <= 59000
        or _data.get('user') != 'platform_test' or not re.fullmatch(r'[a-f0-9]{32}', _data.get('password', ''))):
    raise ImproperlyConfigured('Disposable PostgreSQL manifest does not match the expected test-only identity.')

DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql', 'HOST': '127.0.0.1',
    'PORT': _data['port'], 'NAME': _data['database'], 'USER': 'platform_test', 'PASSWORD': _data['password'],
    # The entire container is disposable. --reuse-db can exercise the schema
    # replayed by manage.py instead of building the large ERP graph twice.
    'CONN_MAX_AGE': 0, 'TEST': {'NAME': _data['database']},
    'OPTIONS': {'connect_timeout': 5, 'options': '-c statement_timeout=30000 -c lock_timeout=10000'}}}
DATABASE_ROUTERS = []
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
CELERY_BROKER_URL = 'memory://'
CELERY_RESULT_BACKEND = 'cache+memory://'
CELERY_TASK_ALWAYS_EAGER = False
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
EMAIL_HOST = ''
NVIDIA_API_KEY = ''
RAZORPAY_KEY_ID = ''
RAZORPAY_KEY_SECRET = ''
RAZORPAY_WEBHOOK_SECRET = ''
PLATFORM_RDS_INSTANCE_IDENTIFIER = ''
PLATFORM_PROMETHEUS_URL = ''
PLATFORM_PROMETHEUS_TOKEN = ''
os.environ['WHATSAPP_ACCESS_TOKEN'] = ''
STORAGE_BACKEND = 'local'
DEFAULT_FILE_STORAGE = 'django.core.files.storage.FileSystemStorage'
STORAGES = {'default': {'BACKEND': DEFAULT_FILE_STORAGE}, 'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}
MEDIA_ROOT = str(_manifest.parent / 'media')
MEDIA_URL = '/media/'
for _namespace in ('CLAIMS', 'HR', 'PRODUCT_PAYMENTS', 'HEALTHCARE', 'CLINICAL', 'CONTRACTS', 'SUPPORT'):
    globals()[_namespace+'_PRIVATE_ROOT'] = _manifest.parent / ('private_'+_namespace.lower())
SECRET_KEY = 'isolated-local-postgresql-schema-and-regression-tests-only'
