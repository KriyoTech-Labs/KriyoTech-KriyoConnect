"""Provider capture evidence feeds the existing independently approved receipt ledger."""
from types import SimpleNamespace
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from admin_console.billing import gateway_configured, razorpay_request, verify_checkout_signature, verify_webhook_signature, GatewayError, GatewayUnavailable
from .frontdesk_api import PatientAPI, enabled
from .frontdesk_models import PatientPaymentAttempt
from .hospital_extended_models import HospitalPatientInvoice, HospitalPatientMoney
from .hospital_extended_workflows import patient_group
from .hospital_finance import paid
from .administration_api import consent
from .extension_api import audit
from .administration_api import AdministrationAPI, clinical_rows
from .scope import lock_department_scope


def checkout_enabled(tenant):
    approval = tenant.settings.get("healthcare_patient_checkout", {})
    return bool(gateway_configured() and approval.get("enabled") and approval.get("key_id") == settings.RAZORPAY_KEY_ID and approval.get("reference"))


class StaffPaymentConfiguration(AdministrationAPI):
    def authorized(self, request):
        from .scope import require_shared_access
        self.require({"OWNER"})
        require_shared_access(request)
        if request.membership.branch_scope_enabled:
            raise PermissionDenied("An organization-wide owner must approve the patient-payment merchant.")

    def get(self, request):
        self.authorized(request)
        return Response({"configured": gateway_configured(), "enabled": checkout_enabled(request.tenant),
            "key_id": settings.RAZORPAY_KEY_ID}, headers={"Cache-Control": "private, no-store"})

    @transaction.atomic
    def post(self, request):
        lock_department_scope(request)
        self.authorized(request)
        from tenants.models import Tenant
        tenant = Tenant.objects.select_for_update().get(pk=request.tenant.pk)
        active = serializers.BooleanField().run_validation(request.data.get("enabled"))
        reference = serializers.CharField(max_length=100).run_validation(request.data.get("reference"))
        key = serializers.CharField(max_length=100, allow_blank=True).run_validation(request.data.get("key_id", ""))
        if active and (not gateway_configured() or key != settings.RAZORPAY_KEY_ID or not serializers.BooleanField().run_validation(request.data.get("merchant_verified"))):
            raise ValidationError("Verify that the configured merchant is authorized to collect this hospital's patient invoices.")
        tenant.settings = {**tenant.settings, "healthcare_patient_checkout": {"enabled": active, "key_id": key, "reference": reference}}
        tenant.save(update_fields=["settings"])
        from audit.models import AuditLog
        AuditLog.objects.create(tenant=tenant, actor=request.user, action="healthcare.frontdesk.merchant_approval",
            object_type="tenant", object_id=str(tenant.pk), metadata={"enabled": active, "key_id": key, "reference": reference})
        return Response({"enabled": checkout_enabled(tenant)})


class StaffPaymentReconciliation(AdministrationAPI):
    def rows(self, request):
        self.require({"OWNER", "FINANCE"})
        invoices = clinical_rows(HospitalPatientInvoice, request, {"BILLING"})
        return PatientPaymentAttempt.objects.filter(invoice__in=invoices).select_related("invoice", "receipt")

    def get(self, request):
        return Response({"attempts": [{**payload(row), "invoice_reference": row.invoice.reference}
            for row in self.rows(request).order_by("-created_at")[:100]]}, headers={"Cache-Control": "private, no-store"})

    @transaction.atomic
    def post(self, request):
        lock_department_scope(request)
        row = get_object_or_404(self.rows(request), pk=serializers.UUIDField().run_validation(request.data.get("attempt")))
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=row.invoice.branch_id)
        row = PatientPaymentAttempt.objects.select_for_update().get(pk=row.pk)
        order_id = serializers.RegexField(r"^order_[A-Za-z0-9]+$", max_length=100).run_validation(request.data.get("order_id"))
        try:
            order = razorpay_request("GET", "/orders/"+order_id)
            if (order.get("id") != order_id or order.get("receipt") != row.pk.hex or order.get("amount") != row.amount_minor
                or order.get("currency") != row.currency or (row.order_id and row.order_id != order_id)):
                raise ValidationError("The provider order does not match this attempt.")
            if not row.order_id:
                row.order_id, row.status = order_id, "READY"
                row.save(update_fields=["order_id", "status"])
            if request.data.get("payment_id"):
                payment_id = serializers.RegexField(r"^pay_[A-Za-z0-9]+$", max_length=100).run_validation(request.data["payment_id"])
                captured(row, payment_id)
        except (GatewayError, GatewayUnavailable):
            return Response({"detail": "Provider unavailable. Retry reconciliation."}, status=503)
        audit(request, row.invoice, "frontdesk.payment_reconciled", {"attempt": str(row.pk)})
        return Response(payload(row))


def payload(row):
    return {"id": row.pk, "order_id": row.order_id, "amount": row.amount_minor, "currency": row.currency,
        "key_id": settings.RAZORPAY_KEY_ID, "status": row.status,
        "ledger_status": row.receipt.status if row.receipt_id else None,
        "notice": "Captured payments await independent hospital finance approval before ledger posting."}


def captured(row, payment_id):
    """Caller holds the branch/attempt locks. Never trust browser amounts or statuses."""
    from .delivery_models import HealthcarePatient
    # Existing captures still need reconciliation after registration consolidates
    # an alias or revokes its sign-in. The original order/invoice binding survives.
    canonical = HealthcarePatient.objects.get(pk=patient_group(row.account.patient)[0])
    enabled(canonical, "POST")
    if row.receipt_id:
        if row.payment_id != payment_id:
            raise ValidationError("This order already has different payment evidence.")
        return
    payment = razorpay_request("GET", "/payments/"+payment_id)
    if (payment.get("id") != payment_id or payment.get("order_id") != row.order_id or payment.get("status") != "captured"
        or payment.get("amount") != row.amount_minor or payment.get("currency") != row.currency):
        raise ValidationError("The provider has not confirmed the expected captured payment.")
    if PatientPaymentAttempt.objects.filter(payment_id=payment_id).exclude(pk=row.pk).exists():
        raise ValidationError("Payment evidence is already attributed to another order.")
    from decimal import Decimal
    receipt = HospitalPatientMoney.objects.create(branch=row.invoice.branch, department=row.invoice.department,
        created_by=row.account.user, patient=row.invoice.patient, invoice=row.invoice, kind="RECEIPT", tender="BANK",
        reference="ONLINE-"+row.pk.hex, amount=Decimal(row.amount_minor)/100, currency=row.currency,
        recorded_on=timezone.localdate(), status="PENDING")
    row.payment_id, row.receipt, row.status = payment_id, receipt, "CAPTURED"
    row.save(update_fields=["payment_id", "receipt", "status"])
    audit(SimpleNamespace(tenant=row.invoice.branch.tenant, user=row.account.user), receipt,
        "frontdesk.payment_captured", {"attempt": str(row.pk)})


class PatientPayments(PatientAPI):
    def get(self, request):
        consent(request.patient_account.patient, "ADMINISTRATION")
        return Response({"configured": checkout_enabled(request.tenant), "attempts": [payload(row) for row in
            PatientPaymentAttempt.objects.filter(account=request.patient_account).select_related("receipt").order_by("-created_at")[:100]]})

    @transaction.atomic
    def post(self, request):
        account = request.patient_account
        consent(account.patient, "ADMINISTRATION")
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=account.patient.branch_id)
        key = serializers.UUIDField().run_validation(request.data.get("key"))
        existing = PatientPaymentAttempt.objects.filter(account=account, key=key).first()
        invoice_id = serializers.UUIDField().run_validation(request.data.get("invoice"))
        if existing:
            if existing.invoice_id != invoice_id:
                raise ValidationError("Use a new retry key for a different invoice.")
            return Response(payload(existing))
        if not checkout_enabled(request.tenant):
            return Response({"detail": "Online payments are not configured. Contact the hospital billing desk."}, status=503)
        invoice = get_object_or_404(HospitalPatientInvoice.objects.select_for_update(), pk=invoice_id,
            patient_id__in=patient_group(account.patient), status="POSTED", journal__status="POSTED")
        # This checkout supports two-decimal INR only; no implicit currency conversion.
        if invoice.currency != "INR":
            raise ValidationError("Online checkout currently supports INR invoices only.")
        if PatientPaymentAttempt.objects.filter(invoice=invoice, status__in=["CREATING", "READY", "CAPTURED"]).exclude(receipt__status="POSTED").exists():
            raise ValidationError("Resume the existing payment attempt or ask billing to reconcile it before starting another.")
        pending = HospitalPatientMoney.objects.filter(invoice=invoice, status="PENDING", kind__in=["RECEIPT", "APPLY_DEPOSIT"]).aggregate(total=Sum("amount"))["total"] or 0
        from .cashless_services import insurer_reserved
        amount = invoice.total-paid(invoice)-pending-insurer_reserved(invoice)
        if amount <= 0:
            raise ValidationError("There is no unreserved outstanding balance to pay.")
        row = PatientPaymentAttempt.objects.create(account=account, invoice=invoice, key=key,
            amount_minor=int(amount*100), currency=invoice.currency)
        try:
            order = razorpay_request("POST", "/orders", {"amount": row.amount_minor, "currency": row.currency,
                "receipt": row.pk.hex, "notes": {"workflow": "patient-front-desk", "attempt": str(row.pk)}})
            if not isinstance(order.get("id"), str) or order.get("amount") != row.amount_minor or order.get("currency") != row.currency:
                raise GatewayError("Invalid order")
            row.order_id, row.status = order["id"], "READY"
            row.save(update_fields=["order_id", "status"])
        except (GatewayError, GatewayUnavailable):
            # Preserve the uncertain attempt: do not duplicate an order after a transport timeout.
            row.status = "CREATING"
            row.save(update_fields=["status"])
            return Response({"detail": "Payment order is awaiting provider reconciliation. Contact billing with this attempt reference.", "id": row.pk}, status=503)
        audit(request, invoice, "frontdesk.payment_order_created", {"attempt": str(row.pk)})
        return Response(payload(row), status=201)


class PatientPaymentVerify(PatientAPI):
    @transaction.atomic
    def post(self, request, pk):
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=request.patient_account.patient.branch_id)
        row = get_object_or_404(PatientPaymentAttempt.objects.select_for_update(), account=request.patient_account, pk=pk)
        payment = serializers.RegexField(r"^pay_[A-Za-z0-9]+$", max_length=100).run_validation(request.data.get("payment_id"))
        if not row.order_id or not verify_checkout_signature(row.order_id, payment, request.data.get("signature")):
            raise PermissionDenied("Payment verification failed.")
        try:
            captured(row, payment)
        except (GatewayError, GatewayUnavailable):
            return Response({"detail": "Provider confirmation is unavailable. Retry verification."}, status=503)
        return Response(payload(row))


class PatientPaymentWebhook(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = []

    @transaction.atomic
    def post(self, request):
        if not verify_webhook_signature(request.body, request.headers.get("X-Razorpay-Signature")):
            raise PermissionDenied("Invalid payment callback.")
        if request.data.get("event") != "payment.captured":
            return Response({"status": "IGNORED"})
        entity = request.data.get("payload", {}).get("payment", {}).get("entity", {})
        row = PatientPaymentAttempt.objects.filter(order_id=entity.get("order_id")).first()
        if row is None:
            return Response({"status": "IGNORED"})
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=row.invoice.branch_id)
        row = PatientPaymentAttempt.objects.select_for_update().get(pk=row.pk)
        payment_id = serializers.RegexField(r"^pay_[A-Za-z0-9]+$", max_length=100).run_validation(entity.get("id"))
        try:
            captured(row, payment_id)
        except (GatewayError, GatewayUnavailable):
            return Response({"detail": "Provider confirmation unavailable. Retry callback."}, status=503)
        return Response({"status": row.status})
