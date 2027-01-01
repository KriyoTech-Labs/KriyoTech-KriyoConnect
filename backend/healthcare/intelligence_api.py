"""Explainable operational indicators; no clinical predictions or external AI calls."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from audit.models import AuditLog
from inventory.models import StockMovement
from .asset_views import assets_for
from .claim_views import claims_for
from .delivery_models import AssetActivity, HealthcareTelemetry
from .extension_api import audit, scoped
from .integration_api import require_module
from .scope import require_shared_access, scope_to_selected_branch
from .views import FINANCE, HealthcareAPI, money, page, tagged_invoices


class Intelligence(HealthcareAPI):
    def get(self, request):
        require_module(request, "intelligence")
        require_shared_access(request)
        today = timezone.localdate()
        days = serializers.IntegerField(min_value=7, max_value=365).run_validation(request.query_params.get("days", 30))
        horizon = serializers.IntegerField(min_value=1, max_value=180).run_validation(request.query_params.get("horizon", 30))
        start = today - timedelta(days=days-1)
        movements = scope_to_selected_branch(StockMovement.objects.filter(tenant=request.tenant,
            branch__active=True, branch__tenant=request.tenant, client__isnull=True, status="POSTED", movement_type="ISSUE",
            date__range=(start, today)), request)
        demand = [{"item": row["stock_item__code"], "observed_quantity": str(row["total"]),
                   "suggested_quantity": str((row["total"] / days * horizon).quantize(Decimal("0.001"))),
                   "observations": row["n"], "confidence": "LOW" if row["n"] < 10 else "MODERATE",
                   "method": f"Posted issues over {days} calendar days divided by {days}, multiplied by {horizon}. Human review required."}
                  for row in movements.values("stock_item__code").annotate(total=Sum("quantity"), n=Count("pk")).order_by("stock_item__code")[:200]]
        invoices = tagged_invoices(request).filter(invoice_date__range=(start, today)).exclude(status="REJECTED")
        values = sorted(invoices.values_list("invoice_total", flat=True)[:2000])
        median = ((values[len(values)//2] + values[(len(values)-1)//2]) / 2) if values else Decimal(0)
        anomalies = [{"id": row.pk, "invoice": row.invoice_number, "amount": money(row.invoice_total),
            "reason": f"Invoice total exceeds three times the median invoice ({money(median)}) in the selected window; review context before action."}
            for row in invoices.filter(invoice_total__gt=median*3).order_by("-invoice_total")[:100]] if len(values) >= 5 and median > 0 else []
        claims = claims_for(request) if self.access["features"].get("healthcare_claims", {}).get("enabled") else None
        rejection = list(claims.filter(status="REJECTED", service_date__range=(start, today)).values(
            "policy__department").annotate(count=Count("pk"))) if claims is not None else []
        maintenance = [{"asset": row.pk, "name": row.name, "next_maintenance": row.next_maintenance,
                        "next_calibration": row.next_calibration, "advice": "Follow the recorded manufacturer maintenance and calibration schedule."}
                       for row in assets_for(request).filter(status="ACTIVE").order_by("next_maintenance")[:200]]
        from .administration_api import clinical_rows, DESK
        from .delivery_models import HealthcareAppointment
        no_shows = []
        if request.tenant.settings.get("healthcare_modules", {}).get("operations"):
            observations = clinical_rows(HealthcareAppointment, request, DESK).filter(ends_at__lt=timezone.now(),
                starts_at__date__gte=start, status__in=["COMPLETED", "NO_SHOW"]).values("department", "status").annotate(total=Count("pk"))
            counts = {}
            for row in observations:
                group = counts.setdefault(row["department"], {"COMPLETED": 0, "NO_SHOW": 0})
                group[row["status"]] += row["total"]
            for department, group in counts.items():
                total = group["COMPLETED"] + group["NO_SHOW"]
                no_shows.append({"department": department, "observations": total, "no_shows": group["NO_SHOW"],
                    "historical_no_show_fraction": str((Decimal(group["NO_SHOW"])/total).quantize(Decimal("0.001"))),
                    "method": "Historical fraction among completed and explicitly marked no-show appointments. Not an individual patient prediction."})
        return Response({"as_of": today, "days": days, "horizon": horizon, "demand": demand, "appointment_patterns": no_shows,
            "invoice_anomalies": anomalies, "rejected_claims": rejection, "maintenance": maintenance,
            "limitations": "Descriptive rule-based advice. No trained-model confidence, clinical predictions, automatic purchasing or autonomous maintenance."},
            headers={"Cache-Control": "private, no-store"})


class TelemetryInput(serializers.ModelSerializer):
    asset = serializers.UUIDField()
    class Meta:
        model = HealthcareTelemetry
        fields = ["asset", "source_reference", "measured_at", "metric", "value", "unit"]


class Telemetry(HealthcareAPI):
    readers = FINANCE | {"STORE", "AUDITOR"}
    def get(self, request):
        require_module(request, "intelligence")
        return page(request, scoped(HealthcareTelemetry, request).select_related("asset").order_by("-measured_at"),
            lambda row: {"id": row.pk, "asset": row.asset.name, "metric": row.metric, "value": str(row.value),
                         "unit": row.unit, "measured_at": row.measured_at, "source_reference": row.source_reference})

    @transaction.atomic
    def post(self, request):
        require_module(request, "intelligence")
        self.require(FINANCE | {"STORE"})
        validator = TelemetryInput(data=request.data)
        validator.is_valid(raise_exception=True)
        data = validator.validated_data
        asset = get_object_or_404(assets_for(request).select_for_update(of=("self",)), pk=data.pop("asset"), telemetry_enabled=True)
        if data["metric"] not in {"running_hours", "cycle_count", "ambient_temperature", "power_kwh"} or data["measured_at"] > timezone.now():
            raise ValidationError("Use a supported non-clinical equipment metric with an actual measurement time.")
        units = {"running_hours": {"h", "hours"}, "cycle_count": {"cycles"}, "ambient_temperature": {"C", "°C"}, "power_kwh": {"kWh"}}
        if data["unit"] not in units[data["metric"]] or (data["metric"] != "ambient_temperature" and data["value"] < 0):
            raise ValidationError("Use the supported engineering unit and a nonnegative counter value.")
        existing = HealthcareTelemetry.objects.filter(asset=asset, source_reference=data["source_reference"]).first()
        if existing:
            if any(getattr(existing, key) != value for key, value in data.items()):
                raise ValidationError("This telemetry reference already has different measurements.")
            return Response({"id": existing.pk})
        row = HealthcareTelemetry.objects.create(branch=asset.branch, department=asset.department, asset=asset,
            created_by=request.user, **data)
        audit(request, row, "telemetry.received")
        return Response({"id": row.pk}, status=201)
