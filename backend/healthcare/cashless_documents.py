from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from contracts.document_api import checked_upload, private_headers
from .cashless_api import CashlessAPI, cases, locked
from .cashless_models import CashlessDocument
from .cashless_services import reference, event
from .views import FINANCE


class CashlessDocuments(CashlessAPI):
    parser_classes = [MultiPartParser, FormParser]
    def post(self, request, pk):
        self.require(FINANCE)
        get_object_or_404(cases(request), pk=pk)
        content, filename, media, checksum = checked_upload(request.FILES.get("file"))
        kind = serializers.ChoiceField(choices=["IDENTITY", "COVERAGE", "ESTIMATE", "AUTHORIZATION", "FINAL_BILL", "APPEAL", "OTHER"]).run_validation(request.data.get("kind"))
        ref = reference(request.data.get("reference"))
        stored = None
        try:
            with transaction.atomic():
                case = locked(request, pk)
                if case.status in {"CANCELLED", "CLOSED"} or case.documents.count() >= 200:
                    raise ValidationError("Upload to an open case with fewer than 200 evidence files.")
                if case.documents.filter(checksum_sha256=checksum).exists():
                    raise ValidationError("This evidence file is already attached to this case.")
                stored = CashlessDocument(branch=case.branch, department=case.department, created_by=request.user,
                    case=case, reference=ref, kind=kind, filename=filename, media_type=media, checksum_sha256=checksum, size_bytes=len(content))
                stored.file.save(filename, ContentFile(content), save=False)
                stored.save()
                event(request, case, "DOCUMENT_UPLOADED", ref, snapshot={"document": str(stored.pk), "checksum": checksum})
        except Exception:
            if stored and stored.file.name:
                stored.file.delete(save=False)
            raise
        return private_headers(Response({"id": stored.pk}, status=201))


class CashlessDocumentDownload(CashlessAPI):
    def get(self, request, pk, document_id):
        case = get_object_or_404(cases(request), pk=pk)
        row = get_object_or_404(case.documents, pk=document_id)
        try:
            source = row.file.open("rb")
        except OSError:
            raise NotFound("The private evidence file is unavailable.") from None
        from .extension_api import audit
        audit(request, case, "cashless.document_downloaded", {"document": str(row.pk)})
        response = FileResponse(source, as_attachment=True, filename=row.filename, content_type="application/octet-stream")
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return private_headers(response)
