"""Export loaded Django model metadata without querying business tables."""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
os.environ['DJANGO_TEST_SQLITE'] = '1'

import django

django.setup()
from django.apps import apps

models = []
for model in apps.get_models():
    meta = model._meta
    if meta.app_config.name.startswith(('django.', 'rest_framework', 'django_celery', 'axes', 'allauth')):
        continue
    fields = []
    for field in meta.fields:
        target = field.remote_field.model if field.remote_field else None
        fields.append({
            'name': field.name, 'type': field.get_internal_type(),
            'nullable': field.null, 'unique': field.unique, 'indexed': field.db_index,
            'relation': target._meta.label if target else None,
        })
    models.append({'model': meta.label, 'table': meta.db_table, 'fields': fields,
                   'indexes': [{'name': index.name, 'fields': list(index.fields)} for index in meta.indexes],
                   'constraints': [{'name': item.name, 'type': type(item).__name__} for item in meta.constraints]})
models.sort(key=lambda row: row['model'])
result = {'scope': 'Loaded model metadata only; no database queries, migration application or deployed-schema verification.',
          'models': models}
output = ROOT / 'docs' / 'erp' / 'REGISTERED_MODELS.json'
output.write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps({'registered_project_models': len(models)}))
