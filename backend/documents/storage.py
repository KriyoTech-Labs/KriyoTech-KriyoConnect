from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateDocumentStorage(Storage):
    """No public URLs; private documents are served through authenticated APIs."""

    def __init__(self, namespace):
        self.namespace = namespace

    def _backend(self):
        if getattr(settings, "STORAGE_BACKEND", "local") == "s3":
            from storages.backends.s3boto3 import S3Boto3Storage
            return S3Boto3Storage(location=f"private/{self.namespace}", default_acl="private",
                                 querystring_auth=True, file_overwrite=False)
        return FileSystemStorage(
            location=getattr(settings, f"{self.namespace.upper()}_PRIVATE_ROOT",
                             Path(settings.BASE_DIR) / f"private_{self.namespace}_documents"),
            file_permissions_mode=0o600, directory_permissions_mode=0o700,
        )

    def _open(self, name, mode="rb"):
        return self._backend().open(name, mode)

    def _save(self, name, content):
        return self._backend().save(name, content)

    def delete(self, name):
        return self._backend().delete(name)

    def exists(self, name):
        return self._backend().exists(name)

    def size(self, name):
        return self._backend().size(name)

    def path(self, name):
        return self._backend().path(name)

    def listdir(self, path):
        return self._backend().listdir(path)

    def url(self, name):
        raise ValueError("Private documents require authenticated download routes.")
