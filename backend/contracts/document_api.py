import hashlib
import re

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from audit.models import AuditLog
from healthcare.scope import lock_department_scope
from healthcare.views import FINANCE, HealthcareAPI, inputs, page
from hr.receipt_scanning import InfectedReceipt, ReceiptScannerUnavailable, scan_receipt
from .api import visible_contracts
from .models import ContractAmendment, ContractDocument

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024


class ScannerUnavailable(APIException):
    status_code = 503
    default_detail = "Document scanning is unavailable. Try again after the scanner is configured or restored."


class DocumentInput(serializers.Serializer):
    evidence_reference = serializers.CharField(max_length=100)
    amendment = serializers.IntegerField(min_value=1, required=False, allow_null=True)


def document_row(row):
    return {"id": row.pk, "filename": row.filename, "media_type": row.media_type,
            "size_bytes": row.size_bytes, "checksum_sha256": row.checksum_sha256,
            "version": row.version, "is_current": row.is_current, "amendment": row.amendment_id,
            "evidence_reference": row.evidence_reference, "uploaded_at": row.uploaded_at}


def private_headers(response):
    response["Cache-Control"] = "private, no-store"
    response["Pragma"] = "no-cache"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def checked_upload(uploaded):
    if uploaded is None or not 0 < uploaded.size <= MAX_DOCUMENT_BYTES:
        raise ValidationError("Choose a PDF, PNG or JPEG document up to 10 MB.")
    content = uploaded.read(MAX_DOCUMENT_BYTES + 1)
    if not content or len(content) > MAX_DOCUMENT_BYTES:
        raise ValidationError("The document exceeds the 10 MB limit.")
    name = re.sub(r"[\x00-\x1f\x7f]", "", uploaded.name.replace("\\", "/").rsplit("/", 1)[-1])[:255]
    extension = name.rsplit(".", 1)[-1].lower()
    formats = {"pdf": ("application/pdf", b"%PDF-"), "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
               "jpg": ("image/jpeg", b"\xff\xd8\xff"), "jpeg": ("image/jpeg", b"\xff\xd8\xff")}
    if (extension not in formats or uploaded.content_type != formats[extension][0]
        or not content.startswith(formats[extension][1])):
        raise ValidationError("The filename, content type and file signature must identify a PDF, PNG or JPEG.")
    uploaded.seek(0)
    try:
        if scan_receipt(uploaded) is not True:
            raise ReceiptScannerUnavailable()
    except InfectedReceipt:
        raise ValidationError("The document was rejected by malware scanning.") from None
    except ReceiptScannerUnavailable:
        raise ScannerUnavailable() from None
    digest = hashlib.sha256(content).hexdigest()
    return content, name, formats[extension][0], digest


class ContractDocuments(HealthcareAPI):
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request, pk):
        contract = get_object_or_404(visible_contracts(request), pk=pk)
        rows = contract.documents.exclude(private_file="").order_by("-version", "-pk")
        return private_headers(page(request, rows, document_row))

    def post(self, request, pk):
        self.require(FINANCE)
        get_object_or_404(visible_contracts(request), pk=pk)
        data = inputs(DocumentInput, request.data)
        content, name, media_type, digest = checked_upload(request.FILES.get("file"))
        stored = None
        try:
            with transaction.atomic():
                lock_department_scope(request)
                contract = get_object_or_404(visible_contracts(request).select_for_update(of=("self",)), pk=pk)
                amendment_id = data.get("amendment")
                amendment = get_object_or_404(ContractAmendment, contract=contract, pk=amendment_id) if amendment_id else None
                if contract.documents.exclude(private_file="").filter(checksum_sha256=digest).exists():
                    raise ValidationError("This document is already stored on the contract.")
                version = (contract.documents.aggregate(last=Max("version"))["last"] or 0) + 1
                stored = ContractDocument(contract=contract, document="", filename=name, media_type=media_type,
                    size_bytes=len(content), checksum_sha256=digest, evidence_reference=data["evidence_reference"],
                    amendment=amendment, version=version, uploaded_by=request.user)
                stored.private_file.save(name, ContentFile(content), save=False)
                contract.documents.exclude(private_file="").update(is_current=False)
                stored.save()
                AuditLog.objects.create(tenant=request.tenant, branch=contract.branch, actor=request.user,
                    action="contract.document_uploaded", object_type="contract_document", object_id=str(stored.pk),
                    metadata={"contract": str(contract.pk), "version": version, "checksum": digest,
                              "evidence_reference": stored.evidence_reference})
        except Exception:
            if stored is not None and stored.private_file.name:
                stored.private_file.delete(save=False)
            raise
        return private_headers(Response(document_row(stored), status=201))


class ContractDocumentDownload(HealthcareAPI):
    def get(self, request, pk, document_id):
        contract = get_object_or_404(visible_contracts(request), pk=pk)
        row = get_object_or_404(ContractDocument.objects.exclude(private_file=""), pk=document_id, contract=contract)
        try:
            source = row.private_file.open("rb")
        except (FileNotFoundError, OSError):
            from rest_framework.exceptions import NotFound
            raise NotFound("This private document is unavailable.") from None
        AuditLog.objects.create(tenant=request.tenant, branch=contract.branch, actor=request.user,
            action="contract.document_downloaded", object_type="contract_document", object_id=str(row.pk),
            metadata={"contract": str(contract.pk)})
        response = FileResponse(source, as_attachment=True, filename=row.filename, content_type="application/octet-stream")
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return private_headers(response)
