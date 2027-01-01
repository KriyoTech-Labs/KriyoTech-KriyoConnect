"""Offline money received for an existing assignment; never renews product access."""
import hashlib
import re
from datetime import datetime, time

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework.views import APIView

from hr.receipt_scanning import scan_receipt, InfectedReceipt, ReceiptScannerUnavailable
from tenants.models import Tenant
from .models import AdminAuditLog, AdminStaff, KriyoProductSubscription, Payment, ProductOfflineReceipt
from .permissions import IsAdminStaff
from .standalone_products import product_solution, subscription_payload, StandaloneProductMembership


METHODS = ["BANK_TRANSFER", "NEFT", "RTGS", "IMPS", "CHEQUE", "UPI_OFFLINE", "CASH"]


def private_response(response):
    response["Cache-Control"] = "private, no-store"
    response["Pragma"] = "no-cache"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def receipt_payload(receipt, *, admin):
    prefix = "/admin/products" if admin else "/standalone-products"
    return {
        "number": receipt.receipt_number, "filename": receipt.filename,
        "payment_date": receipt.payment_date, "assignment_id": str(receipt.assignment_id),
        "download_url": f"{prefix}/{receipt.product}/payments/{receipt.payment_id}/receipt",
        **({"request_key": str(receipt.request_key)} if admin else {}),
    }


def product_payment_row(payment, *, admin=False):
    receipt = getattr(payment, "offline_receipt", None)
    return {
        "id": str(payment.pk), "amount_paise": payment.amount, "currency": payment.currency,
        "status": payment.status, "payment_method": payment.payment_method,
        "razorpay_order_id": payment.razorpay_order_id, "razorpay_payment_id": payment.razorpay_payment_id,
        "offline_reference": payment.offline_reference, "billing_cycle": payment.billing_cycle,
        "plan_code": payment.product_plan_code, "plan_name": payment.product_plan_name,
        "price_revision": payment.product_price_revision, "created_at": payment.created_at,
        "paid_at": payment.paid_at, "failure_reason": payment.failure_reason,
        "receipt": receipt_payload(receipt, admin=admin) if receipt else None,
    }


def assignment_balance(subscription):
    """Only the latest unchanged direct assignment is eligible for recording money."""
    if not subscription:
        return None
    event = AdminAuditLog.objects.filter(
        tenant_id=subscription.tenant_id, action="PRODUCT_PLAN_ASSIGNED",
        object_type="KriyoProductSubscription", object_id=str(subscription.pk),
    ).order_by("-created_at", "-pk").first()
    if not event:
        return None
    saved = event.metadata.get("assignment", {})
    current = subscription_payload(subscription)
    for key in ("plan_code", "plan_name", "billing_cycle", "currency", "price_amount_paise", "price_revision", "included_features"):
        if saved.get(key) != current.get(key):
            return None
    for key in ("starts_at", "current_period_end"):
        if not saved.get(key) or parse_datetime(saved[key]) != current.get(key):
            return None
    paid = ProductOfflineReceipt.objects.filter(assignment=event).aggregate(total=Sum("payment__amount"))["total"] or 0
    return {
        "id": str(event.pk), "amount_paise": subscription.price_amount,
        "recorded_paise": paid, "remaining_paise": max(0, (subscription.price_amount or 0) - paid),
        "currency": subscription.currency, "today": str(timezone.localdate()),
    }


class OfflineInput(serializers.Serializer):
    assignment_id = serializers.UUIDField()
    request_key = serializers.UUIDField()
    amount_paise = serializers.IntegerField(min_value=1, max_value=999999999999)
    payment_date = serializers.DateField()
    reference = serializers.CharField(max_length=120)
    payment_method = serializers.ChoiceField(choices=METHODS)
    reason = serializers.CharField(min_length=8, max_length=500)
    receipt = serializers.FileField(max_length=255)

    def validate_reference(self, value):
        if re.search(r"[\x00-\x1f\x7f]", value):
            raise serializers.ValidationError("Use a reference without control characters.")
        reference = value.strip().upper()
        if len(reference) > 120:
            raise serializers.ValidationError("The normalized reference must be at most 120 characters.")
        return reference

    def validate_payment_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("Payment date cannot be in the future.")
        return value

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: "Unknown field." for key in sorted(unknown)})
        return attrs


class ScannerUnavailable(APIException):
    status_code = 503
    default_detail = "Receipt scanning is unavailable. Configure or restore the receipt malware scanner and retry."


def checked_receipt(upload):
    if not 0 < upload.size <= 10 * 1024 * 1024:
        raise serializers.ValidationError({"receipt": "Choose a PDF, PNG or JPEG receipt up to 10 MB."})
    content = upload.read(10 * 1024 * 1024 + 1)
    filename = re.sub(r"[\x00-\x1f\x7f]", "", upload.name.replace("\\", "/").rsplit("/", 1)[-1])[:255]
    extension = filename.rsplit(".", 1)[-1].lower()
    formats = {"pdf": ("application/pdf", b"%PDF-"), "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
               "jpg": ("image/jpeg", b"\xff\xd8\xff"), "jpeg": ("image/jpeg", b"\xff\xd8\xff")}
    if (len(content) > 10 * 1024 * 1024 or extension not in formats
        or upload.content_type != formats[extension][0] or not content.startswith(formats[extension][1])):
        raise serializers.ValidationError({"receipt": "The filename, content type and file contents must identify a PDF, PNG or JPEG."})
    upload.seek(0)
    try:
        if scan_receipt(upload) is not True:
            raise ReceiptScannerUnavailable()
    except InfectedReceipt:
        raise serializers.ValidationError({"receipt": "Receipt rejected by malware scanning."}) from None
    except ReceiptScannerUnavailable:
        raise ScannerUnavailable() from None
    return content, filename, formats[extension][0], hashlib.sha256(content).hexdigest()


class StandaloneOfflinePaymentRecord(APIView):
    permission_classes = [IsAdminStaff]
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, product, subscription_id):
        product_solution(product)
        original = get_object_or_404(KriyoProductSubscription, pk=subscription_id, product=product, tenant__is_deleted=False)
        serializer = OfflineInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        content, filename, media, checksum = checked_receipt(data["receipt"])
        stored = None
        try:
            with transaction.atomic():
                get_object_or_404(Tenant.objects.select_for_update(), pk=original.tenant_id, is_deleted=False)
                sub = KriyoProductSubscription.objects.select_for_update().get(pk=original.pk)
                existing = ProductOfflineReceipt.objects.select_related("payment").filter(request_key=data["request_key"]).first()
                if existing:
                    same = (existing.tenant_id == sub.tenant_id and existing.product == product
                            and existing.assignment_id == data["assignment_id"] and existing.reference == data["reference"]
                            and existing.payment_date == data["payment_date"] and existing.checksum_sha256 == checksum
                            and existing.payment.amount == data["amount_paise"] and existing.payment.payment_method == data["payment_method"])
                    if not same:
                        return Response({"error": "This request key has already been used for a different payment."}, status=409)
                    return private_response(Response({"payment": product_payment_row(existing.payment, admin=True), "assignment": assignment_balance(sub)}))
                balance = assignment_balance(sub)
                if not balance or balance["id"] != str(data["assignment_id"]):
                    return Response({"error": "The paid assignment changed. Reload payment history before recording a payment."}, status=409)
                if data["amount_paise"] > balance["remaining_paise"]:
                    raise serializers.ValidationError({"amount_paise": "Amount exceeds the unpaid balance of this assignment."})
                if ProductOfflineReceipt.objects.filter(tenant_id=sub.tenant_id, product=product, reference=data["reference"]).exists():
                    return Response({"error": "This payment reference is already recorded for this client's product."}, status=409)
                payment = Payment.objects.create(
                    tenant_id=sub.tenant_id, product_subscription=sub, amount=data["amount_paise"], currency=sub.currency,
                    product_plan_code=sub.plan_code, product_plan_name=sub.plan_name,
                    product_price_revision=sub.price_revision, product_included_features=list(sub.included_features),
                    billing_cycle=sub.billing_cycle, offline_reference=data["reference"], payment_method=data["payment_method"],
                    status=Payment.Status.PAID, paid_at=timezone.make_aware(datetime.combine(data["payment_date"], time.min)),
                )
                stored = ProductOfflineReceipt(
                    payment=payment, assignment_id=data["assignment_id"], tenant_id=sub.tenant_id, product=product,
                    request_key=data["request_key"], reference=data["reference"], payment_date=data["payment_date"],
                    filename=filename, media_type=media, size_bytes=len(content), checksum_sha256=checksum, recorded_by=request.user,
                )
                stored.receipt_number = f"{'KCRM' if product == 'kriyocrm' else 'KHLT'}-{stored.pk.hex[:16].upper()}"
                stored.file.save(filename, ContentFile(content), save=False)
                stored.save()
                AdminAuditLog.objects.create(
                    actor=request.user, actor_role=request.admin_staff.role, tenant_id=sub.tenant_id,
                    action="PRODUCT_OFFLINE_PAYMENT_RECORDED", object_type="Payment", object_id=str(payment.pk), reason=data["reason"],
                    metadata={"product": product, "assignment_id": balance["id"], "amount_paise": payment.amount,
                              "payment_date": str(stored.payment_date), "reference": stored.reference,
                              "receipt_number": stored.receipt_number, "access_period_changed": False},
                )
                return private_response(Response({"payment": product_payment_row(payment, admin=True), "assignment": assignment_balance(sub)}, status=201))
        except Exception as error:
            if stored and stored.file.name:
                stored.file.delete(save=False)
            if isinstance(error, IntegrityError):
                return Response({"error": "This offline payment reference or request has already been recorded."}, status=409)
            raise


def download_receipt(request, product, payment_id, *, admin):
    filters = {"payment_id": payment_id, "product": product, "tenant__is_deleted": False}
    if not admin:
        filters["tenant_id"] = request.tenant.pk
    receipt = get_object_or_404(ProductOfflineReceipt.objects.select_related("payment"), **filters)
    try:
        source = receipt.file.open("rb")
    except OSError:
        return Response({"error": "The receipt file is unavailable. Contact an administrator."}, status=404)
    AdminAuditLog.objects.create(
        actor=request.user, actor_role=request.admin_staff.role if admin else request.membership.role,
        tenant_id=receipt.tenant_id, action="PRODUCT_RECEIPT_DOWNLOADED", object_type="Payment", object_id=str(payment_id),
        metadata={"product": product, "receipt_number": receipt.receipt_number},
    )
    return private_response(FileResponse(source, as_attachment=True, filename=receipt.filename, content_type=receipt.media_type))


class AdminProductReceiptDownload(APIView):
    permission_classes = [IsAdminStaff]
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN]

    def get(self, request, product, payment_id):
        product_solution(product)
        return download_receipt(request, product, payment_id, admin=True)


class WorkspaceProductReceiptDownload(APIView):
    permission_classes = [StandaloneProductMembership]

    def get(self, request, product, payment_id):
        return download_receipt(request, product, payment_id, admin=False)
