from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.permissions import BasePermission
from rest_framework.views import APIView

from accounts.models import Membership
from tenants.models import Tenant

from .billing import (
    GatewayError,
    GatewayUnavailable,
    add_cycle,
    gateway_configured,
    razorpay_request,
    verify_checkout_signature,
)
from .models import (
    AdminAuditLog,
    AdminStaff,
    Feature,
    KriyoProductPrice,
    KriyoProductSubscription,
    Payment,
    StandaloneProduct,
    Subscription,
)
from .permissions import IsAdminStaff


PRODUCT_SOLUTIONS = {
    StandaloneProduct.HEALTHCARE: "KriyoHealth",
    StandaloneProduct.CRM: "KriyoCRM",
}


def product_solution(product):
    try:
        return PRODUCT_SOLUTIONS[product]
    except KeyError as error:
        raise NotFound("Standalone product not found.") from error


def standalone_price(product):
    product_solution(product)
    return KriyoProductPrice.objects.get_or_create(
        product=product,
        defaults={"active": False, "currency": "INR", "plan_catalog": []},
    )[0]


def product_catalog_plan(price, plan_code, *, active_only=False):
    return next(
        (
            plan
            for plan in (price.plan_catalog or [])
            if plan.get("code") == plan_code and (not active_only or plan.get("active"))
        ),
        None,
    )


def standalone_price_payload(price):
    features = Feature.objects.filter(
        solution_name=product_solution(price.product),
        is_active=True,
    ).order_by("sort_order", "name", "key")
    return {
        "product": price.product,
        "active": price.active,
        "currency": price.currency,
        "revision": price.revision,
        "plans": price.plan_catalog or [],
        "features": [
            {"key": feature.key, "name": feature.name, "description": feature.description}
            for feature in features
        ],
        "updated_at": price.updated_at.isoformat() if price.updated_at else None,
    }


class StandalonePlanInput(serializers.Serializer):
    code = serializers.SlugField(max_length=30)
    name = serializers.CharField(min_length=2, max_length=80)
    description = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")
    active = serializers.BooleanField(default=True)
    included_features = serializers.ListField(
        child=serializers.SlugField(max_length=80), allow_empty=True,
    )
    monthly_price = serializers.IntegerField(min_value=0, max_value=999999999999)
    quarterly_price = serializers.IntegerField(min_value=0, max_value=999999999999)
    semi_annual_price = serializers.IntegerField(min_value=0, max_value=999999999999)
    annual_price = serializers.IntegerField(min_value=0, max_value=999999999999)

    def validate(self, attrs):
        initial_data = self.initial_data
        unknown = (
            set(initial_data) - set(self.fields)
            if isinstance(initial_data, dict)
            else set()
        )
        if unknown:
            raise serializers.ValidationError({key: "Unknown field." for key in sorted(unknown)})
        if len(set(attrs["included_features"])) != len(attrs["included_features"]):
            raise serializers.ValidationError({"included_features": "Feature keys must be unique."})
        allowed = set(
            Feature.objects.filter(
                solution_name=product_solution(self.context["product"]),
                is_active=True,
            ).values_list("key", flat=True)
        )
        unknown_features = set(attrs["included_features"]) - allowed
        if unknown_features:
            raise serializers.ValidationError({
                "included_features": f"Unknown product feature keys: {', '.join(sorted(unknown_features))}",
            })
        return attrs


class StandalonePricingInput(serializers.Serializer):
    active = serializers.BooleanField(required=False)
    currency = serializers.ChoiceField(choices=["INR"], required=False)
    plans = serializers.ListField(
        child=serializers.JSONField(), min_length=1, max_length=10, required=False,
    )
    reason = serializers.CharField(min_length=8, max_length=500)

    def validate_plans(self, value):
        allowed_fields = set(StandalonePlanInput().fields)
        for index, plan in enumerate(value):
            if isinstance(plan, dict):
                unknown = set(plan) - allowed_fields
                if unknown:
                    raise serializers.ValidationError({
                        index: {key: "Unknown field." for key in sorted(unknown)},
                    })
        serializer = StandalonePlanInput(
            data=value,
            many=True,
            context={"product": self.context["product"]},
        )
        serializer.is_valid(raise_exception=True)
        plans = serializer.validated_data
        codes = [plan["code"] for plan in plans]
        if len(set(codes)) != len(codes):
            raise serializers.ValidationError("Plan codes must be unique.")
        return plans


class StandaloneProductPricingAdmin(APIView):
    permission_classes = [IsAdminStaff]
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN]

    def get(self, request, product):
        price = standalone_price(product)
        return Response(standalone_price_payload(price))

    @transaction.atomic
    def patch(self, request, product):
        product_solution(product)
        serializer = StandalonePricingInput(
            data=request.data,
            context={"product": product},
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        price = standalone_price(product)
        price = KriyoProductPrice.objects.select_for_update().get(pk=price.pk)
        before = standalone_price_payload(price)
        plans = data.get("plans", price.plan_catalog or [])
        if data.get("active", price.active) and not any(
            plan.get("active") and any(
                plan.get(field, 0) > 0
                for field in ("monthly_price", "quarterly_price", "semi_annual_price", "annual_price")
            )
            for plan in plans
        ):
            raise serializers.ValidationError({
                "active": "Configure at least one active plan with a positive billing-cycle price.",
            })
        for field in ("active", "currency", "plans"):
            if field in data:
                setattr(price, "plan_catalog" if field == "plans" else field, data[field])
        price.revision += 1
        price.updated_by = request.user
        price.save()
        after = standalone_price_payload(price)
        AdminAuditLog.objects.create(
            actor=request.user,
            actor_role=request.admin_staff.role,
            action="PRODUCT_PRICE_UPDATED",
            object_type="KriyoProductPrice",
            object_id=str(price.pk),
            reason=data["reason"],
            metadata={"product": product, "before": before, "after": after},
        )
        return Response(after)


class StandaloneTrialInput(serializers.Serializer):
    plan_code = serializers.SlugField(max_length=30)
    trial_days = serializers.IntegerField(min_value=1, max_value=365)
    reason = serializers.CharField(min_length=8, max_length=500)


class StandaloneProductTrialGrant(APIView):
    permission_classes = [IsAdminStaff]
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN]

    @transaction.atomic
    def post(self, request, tenant_id, product):
        product_solution(product)
        tenant = get_object_or_404(
            Tenant.objects.select_for_update().filter(is_deleted=False),
            pk=tenant_id,
        )
        serializer = StandaloneTrialInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        price = KriyoProductPrice.objects.select_for_update().filter(product=product).first()
        plan = product_catalog_plan(price, data["plan_code"], active_only=True) if price else None
        if not price or not price.active or not plan:
            raise serializers.ValidationError({"plan_code": "Select an active, configured product plan."})

        now = timezone.now()
        subscription, _ = KriyoProductSubscription.objects.select_for_update().get_or_create(
            tenant=tenant,
            product=product,
        )
        if (
            subscription.status in {
                KriyoProductSubscription.Status.ACTIVE,
                KriyoProductSubscription.Status.GRACE_PERIOD,
            }
            and standalone_subscription_access(subscription, now)
        ):
            return Response(
                {"error": "An active paid product subscription cannot be replaced with a trial grant."},
                status=409,
            )
        trial_ends_at = now + timedelta(days=data["trial_days"])
        previous = {
            "status": subscription.status,
            "plan_code": subscription.plan_code,
            "trial_ends_at": subscription.trial_ends_at.isoformat() if subscription.trial_ends_at else None,
        }
        subscription.status = KriyoProductSubscription.Status.TRIAL
        subscription.billing_cycle = Subscription.Cycle.MONTHLY
        subscription.plan_code = plan["code"]
        subscription.plan_name = plan["name"]
        subscription.included_features = plan["included_features"]
        subscription.currency = price.currency
        subscription.price_revision = price.revision
        subscription.price_amount = plan["monthly_price"]
        subscription.starts_at = now
        subscription.trial_ends_at = trial_ends_at
        subscription.current_period_end = None
        subscription.next_billing_at = None
        subscription.grace_ends_at = None
        subscription.grant_reason = data["reason"]
        subscription.granted_by = request.user
        subscription.save()
        AdminAuditLog.objects.create(
            actor=request.user,
            actor_role=request.admin_staff.role,
            action="PRODUCT_TRIAL_GRANTED",
            tenant=tenant,
            object_type="KriyoProductSubscription",
            object_id=str(subscription.pk),
            reason=data["reason"],
            metadata={
                "product": product,
                "previous": previous,
                "trial_ends_at": trial_ends_at.isoformat(),
                "trial_days": data["trial_days"],
                "plan_code": plan["code"],
            },
        )
        return Response({
            "tenant_id": str(tenant.pk),
            "product": product,
            "status": subscription.status,
            "plan_code": subscription.plan_code,
            "trial_ends_at": trial_ends_at,
        })


def standalone_subscription_access(subscription, now=None):
    if not subscription:
        return False
    now = now or timezone.now()
    if subscription.status == KriyoProductSubscription.Status.ACTIVE:
        return not subscription.current_period_end or subscription.current_period_end > now
    if subscription.status == KriyoProductSubscription.Status.TRIAL:
        return bool(subscription.trial_ends_at and subscription.trial_ends_at > now)
    if subscription.status == KriyoProductSubscription.Status.GRACE_PERIOD:
        return bool(subscription.grace_ends_at and subscription.grace_ends_at > now)
    return False


def subscription_payload(subscription):
    if not subscription:
        return None
    return {
        "id": str(subscription.pk),
        "status": subscription.status,
        "product": subscription.product,
        "plan_code": subscription.plan_code,
        "plan_name": subscription.plan_name,
        "included_features": subscription.included_features,
        "billing_cycle": subscription.billing_cycle,
        "currency": subscription.currency,
        "price_amount_paise": subscription.price_amount,
        "price_revision": subscription.price_revision,
        "starts_at": subscription.starts_at,
        "current_period_end": subscription.current_period_end,
        "trial_ends_at": subscription.trial_ends_at,
        "grace_ends_at": subscription.grace_ends_at,
        "next_billing_at": subscription.next_billing_at,
    }


class StandalonePaidAssignmentInput(serializers.Serializer):
    plan_code = serializers.SlugField(max_length=30)
    billing_cycle = serializers.ChoiceField(choices=Subscription.Cycle.choices)
    reason = serializers.CharField(min_length=8, max_length=500)
    replace_existing = serializers.BooleanField(default=False)

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: "Unknown field." for key in sorted(unknown)})
        return attrs


class StandaloneProductPaidAssignment(APIView):
    permission_classes = [IsAdminStaff]
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN]

    @transaction.atomic
    def post(self, request, tenant_id, product):
        product_solution(product)
        serializer = StandalonePaidAssignmentInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        tenant = get_object_or_404(
            Tenant.objects.select_for_update().filter(is_deleted=False), pk=tenant_id,
        )
        price = KriyoProductPrice.objects.select_for_update().filter(product=product).first()
        plan = product_catalog_plan(price, data["plan_code"], active_only=True) if price else None
        if not price or not price.active or not plan:
            raise serializers.ValidationError({"plan_code": "Select an active, configured product plan."})
        price_field = {
            Subscription.Cycle.MONTHLY: "monthly_price",
            Subscription.Cycle.QUARTERLY: "quarterly_price",
            Subscription.Cycle.SEMI_ANNUAL: "semi_annual_price",
            Subscription.Cycle.ANNUAL: "annual_price",
        }[data["billing_cycle"]]
        amount = plan.get(price_field, 0)
        if not amount or amount <= 0:
            raise serializers.ValidationError({
                "billing_cycle": "Configure a positive price for this plan and billing cycle before assigning it.",
            })
        subscription = KriyoProductSubscription.objects.select_for_update().filter(
            tenant=tenant, product=product,
        ).first()
        now = timezone.now()
        if (
            subscription
            and subscription.status in {KriyoProductSubscription.Status.ACTIVE, KriyoProductSubscription.Status.GRACE_PERIOD}
            and standalone_subscription_access(subscription, now)
            and not data["replace_existing"]
        ):
            return Response({
                "error": "This client already has paid product access. Confirm replacement to start a new access period immediately.",
                "code": "replacement_required",
            }, status=409)

        def snapshot(value):
            return {
                key: item.isoformat() if hasattr(item, "isoformat") else item
                for key, item in (subscription_payload(value) or {}).items()
            }

        previous = snapshot(subscription)
        created = subscription is None
        subscription = subscription or KriyoProductSubscription(tenant=tenant, product=product)
        period_end = timezone.make_aware(datetime.combine(
            add_cycle(timezone.localdate(now), data["billing_cycle"]), time.min,
        ))
        subscription.status = KriyoProductSubscription.Status.ACTIVE
        subscription.billing_cycle = data["billing_cycle"]
        subscription.currency = price.currency
        subscription.price_amount = amount
        subscription.price_revision = price.revision
        subscription.plan_code = plan["code"]
        subscription.plan_name = plan["name"]
        subscription.included_features = list(plan["included_features"])
        subscription.starts_at = now
        subscription.current_period_end = period_end
        subscription.next_billing_at = period_end
        subscription.trial_ends_at = None
        subscription.grace_ends_at = None
        subscription.grant_reason = data["reason"]
        subscription.granted_by = request.user
        subscription.save()
        AdminAuditLog.objects.create(
            actor=request.user, actor_role=request.admin_staff.role,
            action="PRODUCT_PLAN_ASSIGNED", tenant=tenant,
            object_type="KriyoProductSubscription", object_id=str(subscription.pk),
            reason=data["reason"], metadata={
                "product": product, "previous": previous, "assignment": snapshot(subscription),
                "replace_existing": data["replace_existing"], "payment_recorded": False,
            },
        )
        return Response({
            "tenant_id": str(tenant.pk), "product": product,
            "subscription": subscription_payload(subscription), "payment_recorded": False,
        }, status=201 if created else 200)


class StandaloneProductMembership(BasePermission):
    def has_permission(self, request, view):
        product = view.kwargs.get("product")
        product_solution(product)
        if not request.user or not request.user.is_authenticated:
            return False
        memberships = Membership.objects.filter(
            user=request.user,
            is_active=True,
            tenant__is_deleted=False,
        )
        workspace = request.headers.get("X-Workspace")
        if workspace:
            memberships = memberships.filter(tenant__workspace_key=workspace)
        membership = memberships.select_related("tenant").first()
        if not membership:
            return False
        if membership.branch_scope_enabled:
            raise PermissionDenied("Branch-scoped membership is not supported for product billing.")
        if membership.role not in {Membership.Role.OWNER, Membership.Role.FINANCE}:
            raise PermissionDenied("Workspace owner or finance role required.")
        request.tenant = membership.tenant
        request.membership = membership
        request.product_subscription = KriyoProductSubscription.objects.filter(
            tenant=membership.tenant,
            product=product,
        ).first()
        return True


class StandaloneProductBilling(APIView):
    permission_classes = [StandaloneProductMembership]

    def get(self, request, product):
        price = KriyoProductPrice.objects.filter(product=product).first()
        subscription = request.product_subscription
        from .offline_product_payments import product_payment_row
        return Response({
            "product": product,
            "enabled": standalone_subscription_access(subscription),
            "subscription": subscription_payload(subscription),
            "price": standalone_price_payload(price) if price else None,
            "plans": [
                plan for plan in (price.plan_catalog or [])
                if plan.get("active")
            ] if price and price.active else [],
            "gateway_configured": gateway_configured(),
            "payments": [product_payment_row(payment) for payment in Payment.objects.filter(
                product_subscription=subscription, tenant=request.tenant,
            ).select_related("offline_receipt").order_by("-created_at")[:100]] if subscription else [],
        })

    def post(self, request, product, action):
        if action == "create-order":
            return self.create_order(request, product)
        if action == "verify-payment":
            return self.verify_payment(request, product)
        raise NotFound("Billing action not found.")

    @transaction.atomic
    def create_order(self, request, product):
        if not gateway_configured():
            return Response({"error": "Razorpay is not configured. Checkout is unavailable."}, status=503)
        plan_code = str(request.data.get("plan_code", "")).strip()
        cycle = request.data.get("billing_cycle", Subscription.Cycle.MONTHLY)
        if cycle not in Subscription.Cycle.values:
            return Response({"error": "Select a valid billing cycle."}, status=400)
        tenant = Tenant.objects.select_for_update().get(pk=request.tenant.pk)
        price = KriyoProductPrice.objects.select_for_update().filter(product=product).first()
        plan = product_catalog_plan(price, plan_code, active_only=True) if price else None
        if not price or not price.active or not plan:
            return Response({"error": "This product plan is not available for checkout."}, status=409)
        amount = plan.get({
            Subscription.Cycle.MONTHLY: "monthly_price",
            Subscription.Cycle.QUARTERLY: "quarterly_price",
            Subscription.Cycle.SEMI_ANNUAL: "semi_annual_price",
            Subscription.Cycle.ANNUAL: "annual_price",
        }[cycle])
        if not amount or amount <= 0:
            return Response({"error": "This plan and billing cycle is not available for paid checkout."}, status=409)
        subscription, _ = KriyoProductSubscription.objects.select_for_update().get_or_create(
            tenant=tenant,
            product=product,
        )
        pending = Payment.objects.filter(
            tenant=tenant,
            product_subscription=subscription,
            billing_cycle=cycle,
            product_plan_code=plan_code,
            status=Payment.Status.PENDING,
        ).exclude(razorpay_order_id="").order_by("-created_at").first()
        if pending:
            return Response({
                "payment_id": str(pending.pk),
                "order_id": pending.razorpay_order_id,
                "amount": pending.amount,
                "currency": pending.currency,
                "key_id": settings.RAZORPAY_KEY_ID,
                "product": product,
                "plan_code": pending.product_plan_code,
                "plan_name": pending.product_plan_name,
            })
        import secrets

        try:
            order = razorpay_request("POST", "/orders", {
                "amount": amount,
                "currency": price.currency,
                "receipt": f"KP{secrets.token_hex(18)}",
                "notes": {
                    "tenant_id": str(tenant.pk),
                    "product": product,
                    "product_subscription_id": str(subscription.pk),
                    "billing_cycle": cycle,
                    "price_revision": price.revision,
                    "plan_code": plan_code,
                },
            })
        except GatewayUnavailable:
            return Response({"error": "Razorpay is not configured."}, status=503)
        except GatewayError:
            return Response({"error": "Could not open Razorpay checkout. Retry shortly."}, status=502)
        if order.get("amount") != amount or order.get("currency") != price.currency or not order.get("id"):
            return Response({"error": "Razorpay returned an order that does not match the configured price."}, status=502)
        payment = Payment.objects.create(
            tenant=tenant,
            product_subscription=subscription,
            product_plan_code=plan["code"],
            product_plan_name=plan["name"],
            product_price_revision=price.revision,
            product_included_features=plan["included_features"],
            billing_cycle=cycle,
            razorpay_order_id=order["id"],
            amount=amount,
            currency=price.currency,
            payment_method="RAZORPAY",
        )
        if not standalone_subscription_access(subscription):
            subscription.status = KriyoProductSubscription.Status.ONBOARDING
            subscription.plan_code = plan["code"]
            subscription.plan_name = plan["name"]
            subscription.included_features = plan["included_features"]
            subscription.currency = price.currency
            subscription.price_amount = amount
            subscription.price_revision = price.revision
            subscription.save(update_fields=[
                "status", "plan_code", "plan_name", "included_features", "currency",
                "price_amount", "price_revision", "updated_at",
            ])
        return Response({
            "payment_id": str(payment.pk),
            "order_id": order["id"],
            "amount": amount,
            "currency": price.currency,
            "key_id": settings.RAZORPAY_KEY_ID,
            "product": product,
            "plan_code": plan_code,
            "plan_name": plan["name"],
        }, status=201)

    def verify_payment(self, request, product):
        order_id = str(request.data.get("razorpay_order_id", ""))
        payment_id = str(request.data.get("razorpay_payment_id", ""))
        signature = str(request.data.get("razorpay_signature", ""))
        payment = Payment.objects.select_related("product_subscription").filter(
            tenant=request.tenant,
            product_subscription__tenant=request.tenant,
            product_subscription__product=product,
            razorpay_order_id=order_id,
        ).first()
        if not payment:
            return Response({"error": "Product payment order not found."}, status=404)
        if payment.status == Payment.Status.PAID:
            return Response({"status": "PAID", "product": product})
        if not verify_checkout_signature(order_id, payment_id, signature):
            return Response({"error": "Payment signature could not be verified."}, status=400)
        try:
            remote = razorpay_request("GET", f"/payments/{payment_id}")
        except GatewayUnavailable:
            return Response({"error": "Razorpay is not configured."}, status=503)
        except GatewayError:
            return Response({"error": "Payment remains pending server verification."}, status=502)
        if (
            remote.get("order_id") != payment.razorpay_order_id
            or remote.get("amount") != payment.amount
            or remote.get("currency") != payment.currency
            or remote.get("status") != "captured"
        ):
            return Response({"error": "Razorpay has not confirmed this captured payment."}, status=409)
        payment.razorpay_payment_id = payment_id
        payment.razorpay_signature = signature
        from .billing import activate_paid_subscription

        activate_paid_subscription(
            payment,
            {"source": "standalone_product_verified_checkout", "payment_id": payment_id, "order_id": order_id},
        )
        return Response({"status": "PAID", "product": product})


class StandaloneProductDashboard(APIView):
    permission_classes = [IsAdminStaff]
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN]

    def get(self, request, product):
        product_solution(product)
        queryset = KriyoProductSubscription.objects.filter(
            product=product,
            tenant__is_deleted=False,
        ).select_related("tenant")
        search = request.query_params.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                Q(tenant__name__icontains=search)
                | Q(tenant__workspace_key__icontains=search)
            )
        status_filter = request.query_params.get("status", "").upper()
        if status_filter:
            if status_filter not in KriyoProductSubscription.Status.values:
                raise serializers.ValidationError({"status": "Choose a valid product subscription status."})
            queryset = queryset.filter(status=status_filter)
        plan_filter = request.query_params.get("plan", "")
        if plan_filter:
            queryset = queryset.filter(plan_code=plan_filter)
        created_from = request.query_params.get("created_from", "").strip()
        created_to = request.query_params.get("created_to", "").strip()
        if created_from:
            parsed = parse_date(created_from)
            if not parsed:
                raise serializers.ValidationError({"created_from": "Use an ISO date."})
            queryset = queryset.filter(tenant__created_at__date__gte=parsed)
        if created_to:
            parsed = parse_date(created_to)
            if not parsed:
                raise serializers.ValidationError({"created_to": "Use an ISO date."})
            queryset = queryset.filter(tenant__created_at__date__lte=parsed)

        queryset = queryset.annotate(
            total_collected=Sum("payments__amount", filter=Q(payments__status=Payment.Status.PAID)),
            failed_payments=Count("payments", filter=Q(payments__status=Payment.Status.FAILED)),
            last_paid_at=Max("payments__paid_at", filter=Q(payments__status=Payment.Status.PAID)),
            paid_payments_count=Count("payments", filter=Q(payments__status=Payment.Status.PAID)),
        )
        sort_fields = {
            "name": "tenant__name",
            "-name": "-tenant__name",
            "created": "-created_at",
            "-created": "created_at",
            "total_collected": "total_collected",
            "-total_collected": "-total_collected",
            "last_payment": "last_paid_at",
            "-last_payment": "-last_paid_at",
        }
        sort_by = request.query_params.get("sort", "-created_at")
        queryset = queryset.order_by(sort_fields.get(sort_by, "-created_at"), "pk")
        all_subscriptions = list(queryset)
        now = timezone.now()
        cycle_months = {
            Subscription.Cycle.MONTHLY: 1,
            Subscription.Cycle.QUARTERLY: 3,
            Subscription.Cycle.SEMI_ANNUAL: 6,
            Subscription.Cycle.ANNUAL: 12,
        }
        for subscription in all_subscriptions:
            subscription._computed_mrr = (
                subscription.price_amount // cycle_months.get(subscription.billing_cycle, 1)
                if subscription.status == KriyoProductSubscription.Status.ACTIVE
                and standalone_subscription_access(subscription, now)
                and subscription.price_amount
                else 0
            )
        if sort_by in {"mrr", "-mrr"}:
            all_subscriptions.sort(
                key=lambda row: row._computed_mrr,
                reverse=sort_by == "-mrr",
            )
        page = serializers.IntegerField(min_value=1).run_validation(
            request.query_params.get("page", 1),
        )
        page_size = serializers.IntegerField(min_value=1, max_value=100).run_validation(
            request.query_params.get("page_size", 25),
        )
        paginator = Paginator(all_subscriptions, page_size)
        page_obj = paginator.get_page(page)
        results = []
        for subscription in page_obj.object_list:
            results.append({
                "id": str(subscription.pk),
                "tenant_id": str(subscription.tenant_id),
                "company_name": subscription.tenant.name,
                "workspace_key": subscription.tenant.workspace_key,
                "created_at": subscription.tenant.created_at,
                "product_subscription": subscription_payload(subscription) | {
                    "mrr_paise": subscription._computed_mrr,
                },
                "financial": {
                    "total_collected_paise": subscription.total_collected or 0,
                    "failed_payments": subscription.failed_payments or 0,
                    "last_payment_date": subscription.last_paid_at,
                    "paid_payments_count": subscription.paid_payments_count or 0,
                },
            })

        subscriptions = KriyoProductSubscription.objects.filter(
            product=product,
            tenant__is_deleted=False,
        )
        active_subscriptions = list(
            subscriptions.filter(status=KriyoProductSubscription.Status.ACTIVE)
            .only("status", "current_period_end", "price_amount", "billing_cycle", "trial_ends_at", "grace_ends_at")
        )
        total_mrr = sum(
            row.price_amount // cycle_months.get(row.billing_cycle, 1)
            for row in active_subscriptions
            if row.price_amount and standalone_subscription_access(row, now)
        )
        month_start = timezone.make_aware(datetime.combine(timezone.localdate(now).replace(day=1), time.min))
        current_month_collected = Payment.objects.filter(
            product_subscription__product=product,
            status=Payment.Status.PAID,
            paid_at__gte=month_start,
        ).aggregate(total=Sum("amount"))["total"] or 0
        return Response({
            "product": product,
            "results": results,
            "page": page_obj.number,
            "pages": paginator.num_pages,
            "total": paginator.count,
            "summary": {
                "total_companies": subscriptions.count(),
                "active": subscriptions.filter(status=KriyoProductSubscription.Status.ACTIVE).count(),
                "trial": subscriptions.filter(status=KriyoProductSubscription.Status.TRIAL).count(),
                "past_due": subscriptions.filter(status__in=[
                    KriyoProductSubscription.Status.PAST_DUE,
                    KriyoProductSubscription.Status.GRACE_PERIOD,
                ]).count(),
                "suspended": subscriptions.filter(status=KriyoProductSubscription.Status.SUSPENDED).count(),
                "cancelled": subscriptions.filter(status__in=[
                    KriyoProductSubscription.Status.CANCELLED,
                    KriyoProductSubscription.Status.EXPIRED,
                ]).count(),
                "onboarding": subscriptions.filter(status=KriyoProductSubscription.Status.ONBOARDING).count(),
                "this_month_collected_paise": current_month_collected,
                "total_mrr_paise": total_mrr,
            },
        })


class StandaloneProductPayments(APIView):
    permission_classes = [IsAdminStaff]
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN]

    def get(self, request, product, subscription_id):
        product_solution(product)
        subscription = KriyoProductSubscription.objects.filter(
            pk=subscription_id,
            product=product,
            tenant__is_deleted=False,
        ).first()
        if not subscription:
            raise NotFound("Product subscription not found.")
        from .offline_product_payments import assignment_balance, product_payment_row
        payments = Payment.objects.filter(product_subscription=subscription).select_related("offline_receipt").order_by("-created_at")
        return Response({
            "results": [product_payment_row(payment, admin=True) for payment in payments],
            "assignment": assignment_balance(subscription),
        })
