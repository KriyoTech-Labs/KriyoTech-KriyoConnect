"""Write a verified ZIP64 tenant archive without building a payload in memory."""
import json
from hashlib import sha256
from pathlib import Path, PurePosixPath
from shutil import copyfileobj
from tempfile import TemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from botocore.exceptions import BotoCoreError, ClientError
from django.apps import apps
from django.conf import settings
from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection
from django.db.models import Case, F, FileField, Q, Value, When
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from partners.context import current_schema, validate_schema
from .archive_catalog import EXCLUDED_MODELS, archive_catalog, archive_fields
from .books_recovery import digest
from .erp_snapshot import DATASETS, FILES, verify_file_path

CHUNK = 1024 * 1024
LIMIT = 20 * 1024 ** 3
MANIFEST_SALT = 'platform-tenant-archive-v1'
LEGACY_FILES = {
    'config.DataSubjectRequestRecord.export_file': ('dsar_exports',),
    'config.WhiteLabelConfig.logo_light': ('whitelabel', 'logos'),
    'config.WhiteLabelConfig.logo_dark': ('whitelabel', 'logos'),
    'config.WhiteLabelConfig.favicon': ('whitelabel', 'favicons'),
    'config.WhiteLabelConfig.login_background': ('whitelabel', 'backgrounds'),
    'contracts.ContractDocument.document': ('contracts',),
    'contracts.ContractVersion.document': ('contracts', 'versions'),
    'contracts.ContractObligation.evidence_attachment': ('obligations', 'evidence'),
    'fleet_vehicles.IncidentAttachment.file': ('incidents', 'attachments'),
}


class ArchiveLimitExceeded(ValueError):
    pass


def json_bytes(value):
    return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def other_schemas():
    if connection.vendor != 'postgresql':
        return []
    # A legacy key may predate reseller prefixes. Test its registration across
    # all recognized schemas without reading any other workspace's file bytes.
    with connection.cursor() as cursor:
        cursor.execute("SELECT nspname FROM pg_namespace WHERE nspname='public' OR nspname ~ '^partner_[0-9a-f]{32}$'")
        schemas = [row[0] for row in cursor.fetchall() if row[0] != current_schema()]
    for schema in schemas:
        validate_schema(schema)
    return schemas


def legacy_reference_exclusive(name, tenant, ownership, schemas):
    for qualified in LEGACY_FILES:
        label, field = qualified.rsplit('.', 1)
        model = apps.get_model(label)
        if label not in ownership:
            return False
        rows = model._base_manager.filter(**{field: name})
        if rows.exclude(**{ownership[label]: tenant}).exists():
            return False
        if schemas:
            quote = connection.ops.quote_name
            table = model._meta.db_table
            column = model._meta.get_field(field).column
            with connection.cursor() as cursor:
                for schema in schemas:
                    relation = f'{quote(schema)}.{quote(table)}'
                    cursor.execute('SELECT to_regclass(%s)', [relation])
                    if cursor.fetchone()[0]:
                        cursor.execute(f'SELECT 1 FROM {relation} WHERE {quote(column)} = %s LIMIT 1', [name])
                        if cursor.fetchone():
                            return False
    return True


def verified_reference(row, field, tenant, ownership, schemas):
    file = getattr(row, field.name)
    qualified = f'{row._meta.label}.{field.name}'
    parts = tuple(file.name.split('/'))
    if '\\' in file.name or any(part in {'', '.', '..'} or ':' in part for part in parts):
        raise ValueError('invalid_path')

    if qualified == 'documents.Document.file':
        prefix = () if current_schema() == 'public' else ('resellers', current_schema())
        if parts[:-1] != (*prefix, str(tenant.pk), str(row.pk)):
            raise ValueError('unverified_ownership')
        return 'tenant_key', row.checksum_sha256, row.size_bytes

    for dataset, (name, prefix, checksum, size) in FILES.items():
        if qualified == f'{DATASETS[dataset][0]}.{name}':
            # Apply the same parent-ownership checks as the JSON export.
            for relationship, nullable in DATASETS[dataset][3].items():
                same_tenant = Q(**{f'{relationship}__tenant_id': tenant.pk})
                if nullable:
                    same_tenant |= Q(**{f'{relationship}__isnull': True})
                if not type(row)._base_manager.filter(pk=row.pk).filter(same_tenant).exists():
                    raise ValueError('unverified_ownership')
            try:
                verify_file_path(dataset, row, name, file, prefix, tenant)
            except ValidationError as error:
                raise ValueError('unverified_ownership') from error
            return 'registered_checksum', getattr(row, checksum), getattr(row, size) if size else None

    root = LEGACY_FILES.get(qualified)
    if not root or parts[:len(root)] != root or len(parts) <= len(root):
        raise ValueError('unverified_ownership')
    if not legacy_reference_exclusive(file.name, tenant, ownership, schemas):
        raise ValueError('ambiguous_legacy_key')
    return 'exclusive_legacy_registration', None, None


def verify_local_path(file):
    try:
        root = Path(file.storage.path('')).resolve()
        target = Path(file.storage.path(file.name)).resolve()
    except NotImplementedError:
        return
    if not target.is_relative_to(root):
        raise ValueError('invalid_path')


class ArchiveWriter:
    def __init__(self, tenant, zip_file):
        self.tenant = tenant
        self.zip_file = zip_file
        self.used = 0
        self.limit = getattr(settings, 'PLATFORM_TENANT_ARCHIVE_MAX_BYTES', LIMIT)

    def add_bytes(self, amount):
        self.used += amount
        if self.used > self.limit:
            raise ArchiveLimitExceeded('The archive exceeded the configured export capacity.')

    def rows(self, path, rows):
        checksum = sha256()
        count = size = 0
        with self.zip_file.open(path, 'w', force_zip64=True) as entry:
            for row in rows:
                encoded = json_bytes(row) + b'\n'
                self.add_bytes(len(encoded))
                checksum.update(encoded)
                entry.write(encoded)
                size += len(encoded)
                count += 1
        return {'path': path, 'count': count, 'size_bytes': size, 'sha256': checksum.hexdigest()}

    def file(self, path, file, expected_hash, expected_size):
        verify_local_path(file)
        checksum = sha256()
        size = 0
        with TemporaryFile() as verified, file.open('rb') as source:
            while chunk := source.read(CHUNK):
                size += len(chunk)
                if self.used + size > self.limit:
                    raise ArchiveLimitExceeded('The archive exceeded the configured export capacity.')
                if expected_size is not None and size > expected_size:
                    raise ValueError('checksum_mismatch')
                checksum.update(chunk)
                verified.write(chunk)
            if ((expected_hash is not None and checksum.hexdigest() != expected_hash)
                    or (expected_size is not None and size != expected_size)):
                raise ValueError('checksum_mismatch')
            self.add_bytes(size)
            verified.seek(0)
            with self.zip_file.open(path, 'w', force_zip64=True) as destination:
                copyfileobj(verified, destination, CHUNK)
        return {'path': path, 'size_bytes': size, 'sha256': checksum.hexdigest()}


def scoped_rows(model, scope, tenant, ownership, fields):
    rows = model._base_manager.filter(**{scope: tenant})
    # Customer-visible support messages/files only. Purged artifacts stay purged.
    if model._meta.label in {'admin_console.PlatformSupportMessage', 'admin_console.PlatformSupportEvent',
                            'admin_console.PlatformSupportAttachment'}:
        rows = rows.filter(internal=False)
        if model._meta.label == 'admin_console.PlatformSupportAttachment':
            rows = rows.filter(purged_at__isnull=True)
    guarded = {}
    for field in model._meta.concrete_fields:
        parent_scope = ownership.get(field.related_model._meta.label) if field.is_relation else None
        if field.attname in fields and parent_scope:
            guarded[field.attname] = Case(
                When(Q(**{f'{field.name}__{parent_scope}': tenant}), then=F(field.attname)),
                default=Value(None), output_field=field.target_field,
            )
    if not guarded:
        return rows.order_by('pk').values(*fields).iterator(chunk_size=500)
    aliases = {f'archive_scope_{name}': value for name, value in guarded.items()}
    selected = [f'archive_scope_{name}' if name in guarded else name for name in fields]
    values = rows.annotate(**aliases).order_by('pk').values_list(*selected).iterator(chunk_size=500)
    return (dict(zip(fields, row)) for row in values)


def relation_entries(writer, catalog, ownership):
    relations = {}
    for model, scope in catalog:
        for field in model._meta.local_many_to_many:
            through = field.remote_field.through
            if not through._meta.auto_created:
                continue
            source = field.m2m_field_name()
            target = field.m2m_reverse_field_name()
            target_scope = ownership.get(field.related_model._meta.label)
            rows = through._base_manager.filter(**{f'{source}__{scope}': writer.tenant})
            if target_scope:
                rows = rows.filter(**{f'{target}__{target_scope}': writer.tenant})
            pairs = rows.order_by('pk').values_list(f'{source}_id', f'{target}_id').iterator(chunk_size=500)
            label = f'{model._meta.label}.{field.name}'
            relations[label] = writer.rows(f'relations/{label.lower()}.ndjson',
                ({'source_id': left, 'target_id': right} for left, right in pairs))
    return relations


def file_records(writer, catalog, ownership, schemas, include_files):
    if not include_files:
        return
    for model, scope in catalog:
        fields = [field for field in model._meta.concrete_fields if isinstance(field, FileField)]
        if not fields:
            continue
        rows = model._base_manager.filter(**{scope: writer.tenant})
        if model._meta.label == 'admin_console.PlatformSupportAttachment':
            rows = rows.filter(internal=False, purged_at__isnull=True)
        for row in rows.order_by('pk').iterator(chunk_size=250):
            for field in fields:
                file = getattr(row, field.name)
                if not file:
                    continue
                identity = {'model': model._meta.label, 'record_id': str(row.pk), 'field': field.name}
                record_key = sha256(str(row.pk).encode()).hexdigest()
                path = f'files/{model._meta.label_lower}/{record_key}/{field.name}'
                try:
                    provenance, checksum, size = verified_reference(row, field, writer.tenant, ownership, schemas)
                    entry = writer.file(path, file, checksum, size)
                except ArchiveLimitExceeded:
                    raise
                except ValueError as error:
                    yield {**identity, 'status': 'omitted', 'reason': str(error) if str(error) in {
                        'invalid_path', 'unverified_ownership', 'ambiguous_legacy_key', 'checksum_mismatch'} else 'unreadable'}
                except (OSError, BotoCoreError, ClientError):
                    yield {**identity, 'status': 'omitted', 'reason': 'unreadable'}
                else:
                    yield {**identity, 'status': 'included', 'provenance': provenance,
                           'original_name': PurePosixPath(file.name).name, **entry}


def write_archive(output, tenant, include_files):
    catalog, unscoped = archive_catalog()
    ownership = {model._meta.label: scope for model, scope in catalog}
    with ZipFile(output, 'w', compression=ZIP_DEFLATED, compresslevel=3, allowZip64=True) as zip_file:
        writer = ArchiveWriter(tenant, zip_file)
        manifest = {
            'version': 1, 'scope': 'tenant_erp_archive', 'tenant_id': str(tenant.pk), 'schema': current_schema(),
            'created_at': timezone.now(), 'files_requested': include_files, 'models': {},
            'excluded_models': sorted(EXCLUDED_MODELS), 'shared_or_unscoped_models': unscoped,
            'credential_policy': 'excluded_authentication_models_and_fields',
            'selective_restore_formats': ['tenant_erp_archive', 'signed_json_snapshot'],
            'workspace': {'name': tenant.name, 'key': tenant.workspace_key, 'archived': tenant.is_deleted},
        }
        for model, scope in catalog:
            fields, excluded = archive_fields(model)
            entry = writer.rows(f'data/{model._meta.label_lower}.ndjson', scoped_rows(model, scope, tenant, ownership, fields))
            manifest['models'][model._meta.label] = {**entry, 'omitted_fields': excluded}
        users = apps.get_model('accounts.User').objects.filter(memberships__tenant=tenant).order_by('pk')
        member_fields = ('id', 'username', 'email', 'first_name', 'last_name', 'is_active')
        entry = writer.rows('data/accounts.user.ndjson', users.values(*member_fields).iterator(chunk_size=500))
        manifest['models']['accounts.User'] = {**entry, 'included_fields': member_fields,
            'restriction': 'workspace_members_only'}
        shared = (
            ('contracts.ContractType', 'contract_type', 'contracts.Contract',
             'name code description supported_formats'),
            ('contracts.ContractClauseCategory', 'category', 'contracts.ContractClause',
             'name description associated_risks'),
        )
        manifest['referenced_catalogs'] = {}
        for label, foreign_key, source_label, fields in shared:
            source = apps.get_model(source_label)._base_manager.filter(**{ownership[source_label]: tenant})
            catalog_rows = apps.get_model(label)._base_manager.filter(pk__in=source.values(f'{foreign_key}_id'))
            manifest['referenced_catalogs'][label] = writer.rows(f'catalogs/{label.lower()}.ndjson',
                catalog_rows.order_by('pk').values('id', *fields.split()).iterator(chunk_size=500))
        manifest['relations'] = relation_entries(writer, catalog, ownership)
        file_counts = {'included': 0, 'omitted': 0}

        # Only one ZIP entry can be open for writing. Stage the index on disk
        # while the binary entries are written, then stream the index itself.
        with TemporaryFile() as file_index:
            for entry in file_records(writer, catalog, ownership, other_schemas() if include_files else [], include_files):
                file_counts[entry['status']] += 1
                file_index.write(json_bytes(entry) + b'\n')
            file_index.seek(0)
            manifest['file_index'] = writer.rows('files.ndjson', (json.loads(line) for line in file_index))
        manifest['file_counts'] = file_counts
        # The signed manifest authenticates each NDJSON hash, including the
        # file index with the digest of every included binary entry.
        manifest['integrity'] = signing.TimestampSigner(salt=MANIFEST_SALT).sign(digest(manifest))
        zip_file.writestr('manifest.json', json_bytes(manifest))
    return {'datasets': len(manifest['models']), 'file_counts': file_counts, 'size_bytes': output.tell()}
