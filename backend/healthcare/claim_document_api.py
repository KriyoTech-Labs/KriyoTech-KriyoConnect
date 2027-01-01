from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from audit.models import AuditLog
from contracts.document_api import checked_upload, private_headers
from .claim_views import ClaimAPI, claim_lock, claims_for
from .claims import activity
from .delivery_models import ClaimDocument
from .views import FINANCE, page


class ClaimDocuments(ClaimAPI):
    parser_classes = [MultiPartParser, FormParser]
    def get(self, request, pk):
        claim = get_object_or_404(claims_for(request), pk=pk)
        return private_headers(page(request, claim.documents.order_by("-created_at"), lambda row: {
            "id": row.pk, "filename": row.filename, "kind": row.kind, "reference": row.reference,
            "size_bytes": row.size_bytes, "checksum": row.checksum_sha256, "created_at": row.created_at}))

    def post(self, request, pk):
        self.require(FINANCE)
        get_object_or_404(claims_for(request), pk=pk)
        kind = serializers.ChoiceField(choices=[x[0] for x in ClaimDocument._meta.get_field("kind").choices]).run_validation(request.data.get("kind"))
        reference = serializers.RegexField(r"\A[A-Za-z0-9][A-Za-z0-9._:/-]*\Z", max_length=100).run_validation(request.data.get("reference"))
        content, filename, media, digest = checked_upload(request.FILES.get("file"))
        stored = None
        try:
            with transaction.atomic():
                claim = claim_lock(request, pk)
                if claim.documents.filter(checksum_sha256=digest).exists():
                    raise ValidationError("This evidence is already uploaded to the claim.")
                stored = ClaimDocument(claim=claim, filename=filename, media_type=media,
                    checksum_sha256=digest, size_bytes=len(content), reference=reference, kind=kind, uploaded_by=request.user)
                stored.file.save(filename, ContentFile(content), save=False)
                stored.save()
                activity(claim, request.user, "DOCUMENT_UPLOADED", reference, {"document": str(stored.pk), "kind": kind, "checksum": digest})
        except Exception:
            if stored and stored.file.name:
                stored.file.delete(save=False)
            raise
        return private_headers(Response({"id": stored.pk}, status=201))


class ClaimDocumentDownload(ClaimAPI):
    def get(self, request, pk, document_id):
        claim = get_object_or_404(claims_for(request), pk=pk)
        row = get_object_or_404(ClaimDocument, claim=claim, pk=document_id)
        try:
            source = row.file.open("rb")
        except OSError:
            raise NotFound("The private evidence file is unavailable.") from None
        AuditLog.objects.create(tenant=request.tenant, branch=claim.policy.branch, actor=request.user,
            action="healthcare.claim.document_downloaded", object_type="claim_document", object_id=str(row.pk))
        result = FileResponse(source, as_attachment=True, filename=row.filename, content_type="application/octet-stream")
        result["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return private_headers(result)
