from django.db import transaction
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from .administration_api import AdministrationAPI, clinical_rows, decrypt
from .cashless_models import CashlessCase, CashlessRequest, CashlessQuery
from . import cashless_services as services
from .claim_views import policies_for
from .delivery_models import HealthcarePatient, HealthcareEncounter
from .hospital_extended_workflows import patient_group, with_current_consent, assert_registration_identity
from .hospital_extended_models import HospitalPatientInvoice
from .hospital_workflows import protected
from .scope import lock_department_scope
from .views import page, FINANCE

BILLING = {"BILLING"}


class CashlessAPI(AdministrationAPI):
    readers = FINANCE | {"AUDITOR"}
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not self.access["features"].get("healthcare_claims", {}).get("enabled"):
            raise PermissionDenied("Enable Insurance Claims Intelligence before using cashless workflows.")


def cases(request):
    if request.membership.role not in FINANCE | {"AUDITOR"}:
        return CashlessCase.objects.none()
    rows = clinical_rows(CashlessCase, request, BILLING).filter(patient__branch=F("branch"),
        patient__in=clinical_rows(HealthcarePatient, request, BILLING))
    return with_current_consent(with_current_consent(rows, "ADMINISTRATION"), "INSURANCE").select_related("patient", "encounter", "policy__insurer", "policy__tpa", "invoice__journal", "claim", "final_request", "branch__tenant")


def locked(request, pk):
    lock_department_scope(request)
    candidate = get_object_or_404(cases(request), pk=pk)
    from tenants.models import Branch
    Branch.objects.select_for_update().get(pk=candidate.branch_id)
    return get_object_or_404(cases(request).select_for_update(of=("self",)), pk=pk)


def field(name, kind="text", required=True, choices=None):
    return {"name": name, "type": kind, "required": required, **({"choices": choices} if choices else {})}


def action(name, *fields):
    return {"action": name, "fields": list(fields)}


def case_actions(case, user):
    if case.status in {"CLOSED", "CANCELLED"}:
        return []
    result = [action("VERIFY_COVERAGE", field("reference"), field("coverage_limit", "number"), field("expires_on", "date"), field("content", "textarea")),
        action("MARK_INELIGIBLE", field("reference"), field("content", "textarea"))]
    if case.status == "OPEN":
        result.append(action("ACK_FINAL", field("request", "final_request"), field("reference")))
    if case.status == "FINAL_APPROVED" and not case.claim_id:
        result.append(action("PREPARE_CLAIM", field("reference"), field("tariff_service_code", required=False), field("tariff_unit", required=False), field("tariff_quantity", "number", False)))
    if case.claim_id:
        if case.claim.status in {"SUBMITTED", "REJECTED"}:
            result += [action(name, field("reference"), field("reason", "select", choices=["DOCUMENTS", "COVERAGE", "AUTHORIZATION", "CODING", "AMOUNT", "OTHER"]),
                field("document", "document"), field("assignee", "assignee"), field("due_on", "date"), field("content", "textarea")) for name in ["RECORD_CLAIM_DENIAL", "RECORD_SHORTFALL"]]
        result.append(action("CLOSE", field("reference"), field("content", "textarea")))
    result.append(action("CANCEL_CASE", field("reference"), field("content", "textarea")))
    return result


def request_actions(row, user):
    result = []
    if row.case.status != "OPEN":
        return result
    if row.status == "DRAFT":
        result.append(action("SUBMIT", field("reference"), field("document", "document")))
    if row.status == "SUBMITTED":
        result.append(action("QUERY", field("reference"), field("content", "textarea")))
        if row.created_by_id != user.pk and row.submitted_by_id != user.pk:
            result += [action("APPROVE", field("reference"), field("approved_amount", "number"), field("document", "document"), field("content", "textarea")),
                action("REJECT", field("reference"), field("document", "document"), field("reason", "select", choices=["DOCUMENTS", "COVERAGE", "AUTHORIZATION", "CODING", "AMOUNT", "OTHER"]), field("assignee", "assignee"), field("due_on", "date"), field("content", "textarea"))]
    if row.status == "QUERY":
        result.append(action("ANSWER", field("query", "query"), field("reference"), field("document", "document"), field("content", "textarea")))
    if row.status in {"DRAFT", "SUBMITTED", "QUERY"}:
        result.append(action("CANCEL", field("reference"), field("content", "textarea")))
    return result


def followup_actions(row, user):
    if row.case.status == "CANCELLED":
        return []
    if row.status == "OPEN":
        return [action("APPEAL", field("reference"), field("document", "document"), field("content", "textarea")),
            action("REASSIGN", field("reference"), field("assignee", "assignee"), field("due_on", "date"))]
    if row.status == "SUBMITTED" and row.submitted_by_id != user.pk:
        return [action(name, field("reference"), field("document", "document"), field("content", "textarea")) for name in ["OVERTURNED", "UPHELD"]]
    if row.status == "OVERTURNED" and row.kind == "CLAIM":
        return [action("RESUBMIT_CLAIM", field("reference"), field("content", "textarea"))]
    if row.status in {"OVERTURNED", "UPHELD"}:
        return [action("RESOLVE", field("reference"), field("content", "textarea"))]
    return []


def summary(row):
    received = services.insurer_received(row)
    from .hospital_finance import paid
    active = row.status != "CANCELLED"
    patient_due = max(0, row.invoice_total-paid(row.invoice)-services.insurer_reserved(row.invoice)) if row.invoice_id and active else None
    return {"id": row.pk, "branch": row.branch_id, "reference": row.reference, "patient_reference": row.patient.reference, "encounter_reference": row.encounter.reference,
        "department": row.department, "payer": row.policy.insurer.name, "status": row.status, "coverage_status": row.coverage_status,
        "currency": row.currency, "authorized_amount": str(services.authorized_amount(row)), "insurer_amount": str(row.insurer_amount),
        "insurer_received": str(received), "insurer_outstanding": str(max(0, row.insurer_amount-received) if active else 0),
        "patient_outstanding": str(patient_due) if patient_due is not None else None, "claim": row.claim_id, "version": row.version}


def detail(row, request):
    writable = request.membership.role in FINANCE and row.status not in {"CANCELLED", "CLOSED"}
    from .extension_api import audit
    audit(request, row, "cashless.detail_read")
    return {**summary(row), "policy": row.policy_id, "invoice": row.invoice_id, "coverage_limit": str(row.coverage_limit),
        "coverage_expires_on": row.coverage_expires_on, "coverage_reference": row.coverage_reference,
        "coverage_evidence": decrypt(row.encrypted_coverage) if row.encrypted_coverage else {},
        "actions": case_actions(row, request.user) if writable else [], "can_create_request": writable and row.status == "OPEN",
        "documents": [{"id": item.pk, "reference": item.reference, "filename": item.filename, "kind": item.kind, "checksum": item.checksum_sha256} for item in row.documents.order_by("-created_at")[:200]],
        "requests": [{"id": item.pk, "kind": item.kind, "reference": item.reference, "status": item.status, "requested_amount": str(item.requested_amount),
            "approved_amount": str(item.approved_amount) if item.approved_amount is not None else None, "response_reference": item.response_reference, "due_on": item.due_on,
            "version": item.version, "actions": request_actions(item, request.user) if writable else [],
            "queries": [{"id": query.pk, "reference": query.reference, "content": decrypt(query.encrypted_content).get("content", ""), "answered_at": query.answered_at,
                "answer": decrypt(query.encrypted_answer).get("content", "") if query.encrypted_answer else ""} for query in item.queries.order_by("created_at")]}
            for item in row.requests.select_related("case").order_by("created_at")[:100]],
        "followups": [{"id": item.pk, "kind": item.kind, "reason": item.reason, "reference": item.reference, "status": item.status,
            "content": decrypt(item.encrypted_content).get("content", ""), "due_on": item.due_on, "assignee": item.assignee_id, "version": item.version,
            "actions": followup_actions(item, request.user) if writable else []} for item in row.followups.select_related("case").order_by("created_at")[:100]],
        "events": [{"action": item.action, "reference": item.reference, "content": decrypt(item.encrypted_content).get("content", ""),
            "snapshot": item.snapshot, "created_at": item.created_at} for item in row.events.order_by("-created_at")[:100]]}


class CashlessCases(CashlessAPI):
    def get(self, request):
        rows = cases(request)
        if search := request.query_params.get("search", "").strip()[:100]:
            rows = rows.filter(reference__icontains=search)
        return ResponsePage(request, rows.order_by("-created_at"), summary)

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE)
        lock_department_scope(request)
        patient = get_object_or_404(clinical_rows(HealthcarePatient, request, BILLING), pk=serializers.UUIDField().run_validation(request.data.get("patient")), active=True)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=patient.branch_id)
        assert_registration_identity(patient)
        encounter = get_object_or_404(clinical_rows(HealthcareEncounter, request, BILLING), pk=serializers.UUIDField().run_validation(request.data.get("encounter")),
            patient_id__in=patient_group(patient), branch=patient.branch, department=patient.department)
        policy = get_object_or_404(policies_for(request), pk=serializers.UUIDField().run_validation(request.data.get("policy")), branch=patient.branch, department=patient.department)
        ref = services.reference(request.data.get("reference"))
        if CashlessCase.objects.filter(branch=patient.branch, reference=ref).exists() or CashlessCase.objects.filter(encounter=encounter, policy=policy).exclude(status="CANCELLED").exists():
            raise ValidationError("This case reference or encounter/policy allocation already exists.")
        row = CashlessCase(branch=patient.branch, department=patient.department, created_by=request.user, patient=patient, encounter=encounter, policy=policy,
            reference=ref, currency=request.tenant.settings.get("healthcare_currency", "INR"),
            service_date=serializers.DateField().run_validation(request.data.get("service_date")))
        if not timezone.localtime(encounter.admitted_at).date() <= row.service_date <= timezone.localdate():
            raise ValidationError("Use a recorded service date between encounter admission and today.")
        services.permission(row)
        row.save()
        services.event(request, row, "CREATED", ref)
        return Response(summary(row), status=201, headers={"Cache-Control": "private, no-store"})


def ResponsePage(request, rows, render):
    response = page(request, rows, render)
    response.data["as_of"] = timezone.localdate()
    response["Cache-Control"] = "private, no-store"
    return response


class CashlessDetail(CashlessAPI):
    def get(self, request, pk):
        return Response(detail(get_object_or_404(cases(request), pk=pk), request), headers={"Cache-Control": "private, no-store"})

    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        row = locked(request, pk)
        checked_version(row, request.data)
        operation = serializers.ChoiceField(choices=[item["action"] for item in case_actions(row, request.user)]).run_validation(request.data.get("action"))
        ref = services.reference(request.data.get("reference"))
        content = services.note(request.data.get("content")) if operation in {"VERIFY_COVERAGE", "MARK_INELIGIBLE", "CLOSE", "CANCEL_CASE", "RECORD_CLAIM_DENIAL", "RECORD_SHORTFALL"} else ""
        snapshot = {}
        if operation == "VERIFY_COVERAGE":
            if not row.policy.verification_reference:
                raise ValidationError("Verify this policy through the existing insurance policy service first.")
            row.coverage_limit = services.value(request.data.get("coverage_limit"), True)
            row.coverage_expires_on = serializers.DateField().run_validation(request.data.get("expires_on"))
            if row.coverage_expires_on < timezone.localdate():
                raise ValidationError("Use a current or future expiry for this coverage evidence review.")
            row.policy_fingerprint, row.coverage_status, row.coverage_reference, row.verified_by = services.policy_fingerprint(row.policy), "VERIFIED", ref, request.user
            row.encrypted_coverage = protected({"content": content})
            services.coverage(row)
            snapshot = {"coverage_limit": str(row.coverage_limit), "expires_on": str(row.coverage_expires_on), "policy_fingerprint": row.policy_fingerprint}
        elif operation == "MARK_INELIGIBLE":
            row.coverage_status = "INELIGIBLE"
            row.encrypted_coverage = protected({"content": content})
        elif operation == "ACK_FINAL":
            services.acknowledge_final(request, row, request.data)
        elif operation == "PREPARE_CLAIM":
            snapshot["claim"] = str(services.prepare_claim(request, row, request.data).pk)
        elif operation in {"RECORD_CLAIM_DENIAL", "RECORD_SHORTFALL"}:
            doc = services.document(row, request.data.get("document"))
            from .claims import move, confirmed_settlements
            if operation == "RECORD_CLAIM_DENIAL":
                if row.claim.status == "SUBMITTED":
                    move(row.claim, request.user, row.claim.version, "REJECT", ref, reason=request.data.get("reason", ""), cashless_review=True)
                elif row.claim.status != "REJECTED":
                    raise ValidationError("Only a submitted or already rejected claim can record denial.")
            elif not confirmed_settlements(row.claim).filter(final=True).exists() or services.insurer_received(row) >= row.insurer_amount:
                raise ValidationError("Record a confirmed short-paid final insurer remittance first.")
            work = services.followup(request, row, request.data, "CLAIM" if operation == "RECORD_CLAIM_DENIAL" else "SHORTPAY")
            snapshot = {"followup": str(work.pk), "document": services.document_snapshot(doc)}
        elif operation == "CANCEL_CASE":
            if row.requests.filter(status__in=["DRAFT", "SUBMITTED", "QUERY"]).exists() or row.claim_id and (row.claim.status == "SUBMITTED" or row.claim.settlements.filter(cancelled_at__isnull=True).exists()):
                raise ValidationError("Resolve pending requests; submitted claims and settlement evidence cannot be cancelled through a case.")
            row.status = "CANCELLED"
        else:
            from .hospital_finance import paid
            if not row.invoice_id or services.insurer_received(row) < row.insurer_amount or paid(row.invoice) < row.invoice_total or row.followups.exclude(status="RESOLVED").exists():
                raise ValidationError("Reconcile insurer and patient balances and resolve follow-up work before closing billing coordination.")
            row.status = "CLOSED"
        services.event(request, row, operation, ref, content, snapshot)
        return Response(detail(row, request), headers={"Cache-Control": "private, no-store"})


def checked_version(row, data):
    if row.version != serializers.IntegerField(min_value=1).run_validation(data.get("version")):
        raise ValidationError("This insurance record changed. Refresh before continuing.")


class CashlessRequests(CashlessAPI):
    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        case = locked(request, pk)
        checked_version(case, request.data)
        services.coverage(case)
        if case.requests.count() >= 100:
            raise ValidationError("This case has reached its limit of 100 retained authorization rounds.")
        if case.status != "OPEN" or case.requests.filter(status__in=["DRAFT", "SUBMITTED", "QUERY"]).exists():
            raise ValidationError("Resolve the pending request before creating another authorization round.")
        kind = serializers.ChoiceField(choices=["INITIAL", "ENHANCEMENT", "FINAL"]).run_validation(request.data.get("kind"))
        amount, ceiling = services.value(request.data.get("requested_amount"), True), services.authorized_amount(case)
        if amount > case.coverage_limit or kind == "INITIAL" and ceiling or kind == "ENHANCEMENT" and (not ceiling or amount <= ceiling) or kind == "FINAL" and (not ceiling or amount > ceiling):
            raise ValidationError("Use an initial authorization, a higher cumulative enhancement, or a final amount within the approved ceiling and verified benefit limit.")
        invoice = None
        if kind == "FINAL":
            invoice = get_object_or_404(clinical_rows(HospitalPatientInvoice, request, BILLING), pk=serializers.UUIDField().run_validation(request.data.get("invoice")),
                patient_id__in=patient_group(case.patient), encounter=case.encounter, branch=case.branch, department=case.department, status="POSTED", journal__status="POSTED", currency=case.currency)
            if amount > invoice.total:
                raise ValidationError("Final insurer responsibility cannot exceed the posted invoice.")
        due = serializers.DateField().run_validation(request.data.get("due_on"))
        if due < timezone.localdate():
            raise ValidationError("Choose a current or future follow-up date.")
        ref = services.reference(request.data.get("reference"))
        if case.requests.filter(reference=ref).exists():
            raise ValidationError("Use a new reference for each authorization round.")
        row = CashlessRequest.objects.create(branch=case.branch, department=case.department, created_by=request.user,
            case=case, kind=kind, requested_amount=amount, reference=ref, invoice=invoice, due_on=due,
            assignee=services.assignee(request, case, request.data.get("assignee")))
        services.event(request, case, "REQUEST_CREATED", ref, snapshot={"request": str(row.pk), "kind": kind, "cumulative_amount": str(amount)})
        return Response({"id": row.pk, "version": row.version}, status=201)


class CashlessRequestAction(CashlessAPI):
    @transaction.atomic
    def post(self, request, pk, request_id):
        self.require(FINANCE)
        case = locked(request, pk)
        row = get_object_or_404(case.requests.select_related("case"), pk=request_id)
        checked_version(row, request.data)
        operation = serializers.ChoiceField(choices=[item["action"] for item in request_actions(row, request.user)]).run_validation(request.data.get("action"))
        ref, snapshot = services.reference(request.data.get("reference")), {}
        content = services.note(request.data.get("content")) if operation in {"QUERY", "ANSWER", "APPROVE", "REJECT", "CANCEL"} else ""
        if operation != "CANCEL":
            services.coverage(case)
        if operation == "SUBMIT":
            doc = services.document(case, request.data.get("document"))
            row.submitted_documents = [services.document_snapshot(doc)]
            row.status = "SUBMITTED"
            row.submitted_by = request.user
            snapshot["documents"] = row.submitted_documents
        elif operation == "QUERY":
            CashlessQuery.objects.create(branch=case.branch, department=case.department, created_by=request.user, request=row,
                reference=ref, encrypted_content=protected({"content": content}))
            row.status = "QUERY"
        elif operation == "ANSWER":
            query = get_object_or_404(row.queries, pk=serializers.UUIDField().run_validation(request.data.get("query")), answered_at__isnull=True)
            doc = services.document(case, request.data.get("document"))
            query.answered_at, query.answered_by, query.encrypted_answer = timezone.now(), request.user, protected({"content": content})
            query.save()
            if not row.queries.filter(answered_at__isnull=True).exists():
                row.status = "SUBMITTED"
            snapshot["document"] = services.document_snapshot(doc)
        elif operation in {"APPROVE", "REJECT"}:
            if case.requests.filter(response_reference=ref).exclude(pk=row.pk).exists():
                raise ValidationError("This payer response reference is already recorded.")
            doc = services.document(case, request.data.get("document"))
            row.response_reference, row.decision_by = ref, request.user
            snapshot["document"] = services.document_snapshot(doc)
            if operation == "APPROVE":
                approved = services.value(request.data.get("approved_amount"), True)
                ceiling = services.authorized_amount(case)
                if approved > min(row.requested_amount, case.coverage_limit) or row.kind == "ENHANCEMENT" and approved <= ceiling or row.kind == "FINAL" and approved > ceiling:
                    raise ValidationError("Record a cumulative approval within the requested and currently verified limits.")
                row.approved_amount, row.status = approved, "APPROVED"
                snapshot["cumulative_approved_amount"] = str(approved)
            else:
                work = services.followup(request, case, request.data, "AUTHORIZATION", row)
                snapshot["followup"] = str(work.pk)
                row.status = "REJECTED"
        else:
            row.status = "CANCELLED"
        row.version += 1
        row.save()
        services.event(request, case, "REQUEST_"+operation, ref, content, {"request": str(row.pk), **snapshot})
        return Response(detail(case, request), headers={"Cache-Control": "private, no-store"})


class CashlessFollowupAction(CashlessAPI):
    @transaction.atomic
    def post(self, request, pk, followup_id):
        self.require(FINANCE)
        case = locked(request, pk)
        row = get_object_or_404(case.followups.select_related("case"), pk=followup_id)
        checked_version(row, request.data)
        operation = serializers.ChoiceField(choices=[item["action"] for item in followup_actions(row, request.user)]).run_validation(request.data.get("action"))
        ref = services.reference(request.data.get("reference"))
        content, snapshot = services.note(request.data.get("content")) if operation != "REASSIGN" else "", {}
        if operation in {"APPEAL", "OVERTURNED", "UPHELD"}:
            doc = services.document(case, request.data.get("document"))
            snapshot["document"] = services.document_snapshot(doc)
        if operation == "APPEAL":
            row.status = "SUBMITTED"
            row.submitted_by = request.user
        elif operation in {"OVERTURNED", "UPHELD"}:
            row.status = operation
        elif operation == "REASSIGN":
            row.assignee = services.assignee(request, case, request.data.get("assignee"))
            row.due_on = serializers.DateField().run_validation(request.data.get("due_on"))
            if row.due_on < timezone.localdate():
                raise ValidationError("Use a current or future deadline.")
            row.notified_on = None
        elif operation == "RESUBMIT_CLAIM":
            services.claim_binding(case.claim)
            if case.claim.status != "REJECTED":
                raise ValidationError("Only the original rejected claim can be resubmitted by this appeal.")
            from .claims import move
            checks = move(case.claim, request.user, case.claim.version, "VALIDATE", cashless_review=True)
            if any(item["status"] == "FAIL" for item in checks):
                raise ValidationError({"checks": checks})
            move(case.claim, request.user, case.claim.version, "SUBMIT", ref, cashless_review=True)
            row.status = "RESOLVED"
        else:
            if row.kind == "SHORTPAY" and services.insurer_received(case) < case.insurer_amount:
                raise ValidationError("Reconcile the insurer shortfall before resolving this follow-up.")
            row.status = "RESOLVED"
        row.version += 1
        row.save()
        services.event(request, case, "FOLLOWUP_"+operation, ref, content, {"followup": str(row.pk), **snapshot})
        return Response(detail(case, request), headers={"Cache-Control": "private, no-store"})
