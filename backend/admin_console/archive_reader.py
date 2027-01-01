"""Read only signed and checksummed members needed by a restore selection."""
import json
from datetime import timedelta
from hashlib import sha256
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, _ECD_ENTRIES_TOTAL, _ECD_SIZE, _EndRecData
from zlib import error as DeflateError

from django.conf import settings
from django.core import signing
from rest_framework.exceptions import ValidationError

from partners.context import current_schema
from .archive_writer import CHUNK, LIMIT, MANIFEST_SALT
from .books_recovery import MAX_SNAPSHOT_BYTES, digest

LINE_LIMIT = 4 * 1024 ** 2
DIRECTORY_LIMIT = 64 * 1024 ** 2
ERROR = 'The ZIP archive is malformed or failed its integrity check.'


def archive_byte_limit():
    return getattr(settings, 'PLATFORM_TENANT_ARCHIVE_MAX_BYTES', LIMIT)


class ArchiveReader:
    def __init__(self, source, tenant_id):
        self.source = source
        self.tenant_id = str(tenant_id)
        self.selected_bytes = 0

    def __enter__(self):
        try:
            # zipfile reads the entire central directory on open. Inspect its
            # standard/ZIP64 footer first and enforce a separate memory bound.
            footer = _EndRecData(self.source)
            if (not footer or not 0 <= footer[_ECD_SIZE] <= DIRECTORY_LIMIT
                    or not 1 <= footer[_ECD_ENTRIES_TOTAL] <= 250_000):
                raise ValueError
            self.zip = ZipFile(self.source, allowZip64=True)
            names = self.zip.namelist()
            if len(names) != len(set(names)):
                raise ValueError
            with self.member('manifest.json', LINE_LIMIT) as manifest:
                data = json.load(manifest)
            signature = data.pop('integrity')
            if (not isinstance(signature, str) or len(signature) > 256
                    or signing.TimestampSigner(salt=MANIFEST_SALT).unsign(signature, max_age=timedelta(days=90)) != digest(data)
                    or data['version'] != 1 or data['scope'] != 'tenant_erp_archive'
                    or data['tenant_id'] != self.tenant_id or data['schema'] != current_schema()):
                raise ValueError
            self.manifest = data
            self.fingerprint = digest(data)
            return self
        except (BadZipFile, DeflateError, signing.BadSignature, KeyError, AttributeError, TypeError, OSError,
                ValueError, RuntimeError, RecursionError) as error:
            if hasattr(self, 'zip'):
                self.zip.close()
            raise ValidationError('Choose an intact ZIP archive issued for this tenant and reseller by this installation within 90 days.') from error

    def __exit__(self, kind, error, trace):
        self.zip.close()
        if kind and issubclass(kind, (BadZipFile, DeflateError, EOFError, OSError, RuntimeError)):
            raise ValidationError(ERROR) from error

    def member(self, path, max_bytes, *, exact=None):
        info = self.zip.getinfo(path)
        if (info.is_dir() or info.compress_type not in {ZIP_DEFLATED, ZIP_STORED} or info.flag_bits & 1
                or not 0 <= info.file_size <= max_bytes or exact is not None and info.file_size != exact):
            raise ValueError(ERROR)
        return self.zip.open(info)

    def rows(self, descriptor, expected_path, predicate):
        rows = []
        checksum = sha256()
        size = count = 0
        try:
            if descriptor['path'] != expected_path:
                raise ValueError
            with self.member(expected_path, archive_byte_limit(), exact=descriptor['size_bytes']) as entry:
                while line := entry.readline(LINE_LIMIT + 1):
                    count += 1
                    size += len(line)
                    if len(line) > LINE_LIMIT or size > descriptor['size_bytes']:
                        raise ValueError
                    checksum.update(line)
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError
                    if predicate(row):
                        self.selected_bytes += len(line)
                        if self.selected_bytes > MAX_SNAPSHOT_BYTES or len(rows) >= 20_000:
                            raise ValidationError('The selected records exceed the preview capacity. Select fewer records.')
                        rows.append(row)
            if (size, count, checksum.hexdigest()) != (descriptor['size_bytes'], descriptor['count'], descriptor['sha256']):
                raise ValueError
        except (KeyError, TypeError, ValueError, RecursionError) as error:
            raise ValidationError(ERROR) from error
        return rows

    def dataset(self, label, predicate):
        descriptor = self.manifest['models'].get(label)
        if descriptor is None:
            raise ValidationError(f'This archive does not contain the {label} dataset.')
        return self.rows(descriptor, f'data/{label.lower()}.ndjson', predicate)

    def copy_document(self, output, document, index):
        pk = document['id']
        path = f"files/documents.document/{sha256(pk.encode()).hexdigest()}/file"
        expected = (document['size_bytes'], document['checksum_sha256'])
        if not index or index.get('status') != 'included':
            raise ValidationError('The archive omitted a selected document or its bytes.')
        if (index['path'], index['size_bytes'], index['sha256']) != (path, *expected):
            raise ValidationError('The document does not match its signed file registration.')
        checksum = sha256()
        size = 0
        try:
            with self.member(path, archive_byte_limit(), exact=expected[0]) as member:
                while chunk := member.read(CHUNK):
                    size += len(chunk)
                    if size > expected[0]:
                        raise ValueError
                    checksum.update(chunk)
                    output.write(chunk)
            if (size, checksum.hexdigest()) != expected:
                raise ValueError
        except (KeyError, ValueError) as error:
            raise ValidationError(ERROR) from error
        output.seek(0)
