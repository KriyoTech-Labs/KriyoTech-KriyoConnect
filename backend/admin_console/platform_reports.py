from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.db.models import Count, OuterRef, Subquery, Sum
from django.utils import timezone
from rest_framework import serializers
from .models import BillingInvoice, Payment, PaymentRefund, Subscription, KriyoHRSubscription, KriyoProductSubscription
from .platform_subscriptions import subscription_definition
from .platform_views import PlatformView, page_response


class RevenueFilters(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    industry = serializers.CharField(max_length=80, required=False)
    organization = serializers.UUIDField(required=False)
    plan = serializers.UUIDField(required=False)


class Revenue(PlatformView):
    capabilities = {'GET': 'billing.read'}

    def get(self, request):
        form = RevenueFilters(data=request.query_params)
        form.is_valid(raise_exception=True)
        filters = form.validated_data
        today = timezone.localdate()
        start, end = filters.get('start', today.replace(day=1)), filters.get('end', today)
        if start > end or end - start > timedelta(days=366*5):
            raise serializers.ValidationError('Choose an ordered date range of at most five years.')
        payments = Payment.objects.filter(tenant__is_deleted=False, status__in=['PAID', 'PARTIALLY_REFUNDED', 'REFUNDED'], paid_at__date__gte=start, paid_at__date__lte=end)
        refunds = PaymentRefund.objects.filter(tenant__is_deleted=False, status='PROCESSED')
        invoices = BillingInvoice.objects.filter(tenant__is_deleted=False, status__in=['ISSUED', 'PAYMENT_PENDING', 'OVERDUE'])
        latest = Subscription.objects.filter(tenant_id=OuterRef('tenant_id')).order_by('-created_at', '-pk').values('pk')[:1]
        subscriptions = Subscription.objects.filter(tenant__is_deleted=False, status='ACTIVE', pk=Subquery(latest)).select_related('plan', 'plan_version')
        for name, lookup in [('organization', 'tenant_id'), ('industry', 'tenant__settings__industry')]:
            if name in filters:
                payments, invoices, subscriptions = (rows.filter(**{lookup: filters[name]}) for rows in (payments, invoices, subscriptions))
                refunds = refunds.filter(**{lookup: filters[name]})
        if 'plan' in filters:
            payments = payments.filter(requested_plan_id=filters['plan'])
            invoices = invoices.filter(subscription__plan_id=filters['plan'])
            subscriptions = subscriptions.filter(plan_id=filters['plan'])
            refunds = refunds.filter(payment__requested_plan_id=filters['plan'])
        collected = dict(payments.values('currency').annotate(total=Sum('amount')).values_list('currency', 'total'))
        undated_refunds = dict(refunds.filter(processed_at__isnull=True).values('payment__currency').annotate(total=Count('pk')).values_list('payment__currency', 'total'))
        returned = dict(refunds.filter(processed_at__date__gte=start, processed_at__date__lte=end)
                        .values('payment__currency').annotate(total=Sum('amount')).values_list('payment__currency', 'total'))
        outstanding = dict(invoices.values('currency').annotate(total=Sum('total_amount')).values_list('currency', 'total'))
        mrr, plan_mrr = defaultdict(Decimal), defaultdict(Decimal)
        unpriced = defaultdict(int)
        for sub in subscriptions:
            definition = subscription_definition(sub)
            prices = definition or {name: getattr(sub.plan, name) for name in ['monthly_price', 'quarterly_price', 'semi_annual_price', 'annual_price', 'currency']}
            field, divisor = {'MONTHLY': ('monthly_price', 1), 'QUARTERLY': ('quarterly_price', 3), 'SEMI_ANNUAL': ('semi_annual_price', 6), 'ANNUAL': ('annual_price', 12)}[sub.billing_cycle]
            if prices.get(field) is None:
                unpriced[prices['currency']] += 1
                continue
            monthly = Decimal(prices[field]) / divisor
            mrr[prices['currency']] += monthly
            plan_mrr[(str(sub.plan_id), sub.plan.name, prices['currency'])] += monthly
        # Independently billed products keep their own verified price snapshots.
        if 'plan' not in filters:
            from .kriyohr_products import subscription_access
            from .standalone_products import standalone_subscription_access
            for model, access in [(KriyoHRSubscription, subscription_access), (KriyoProductSubscription, standalone_subscription_access)]:
                rows = model.objects.filter(tenant__is_deleted=False, status='ACTIVE')
                if 'organization' in filters:
                    rows = rows.filter(tenant_id=filters['organization'])
                if 'industry' in filters:
                    rows = rows.filter(tenant__settings__industry=filters['industry'])
                for row in rows:
                    if access(row):
                        if row.price_amount is None:
                            unpriced[row.currency] += 1
                            continue
                        divisor = {'MONTHLY': 1, 'QUARTERLY': 3, 'SEMI_ANNUAL': 6, 'ANNUAL': 12}[row.billing_cycle]
                        monthly = Decimal(row.price_amount) / divisor
                        mrr[row.currency] += monthly
                        label = getattr(row, 'product', 'kriyohr')
                        plan_mrr[(label, row.plan_name, row.currency)] += monthly
        def amount(value):
            return int(Decimal(value).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        rows = [{'currency': currency, 'cash_collected_minor_units': collected.get(currency, 0),
                 'processed_refunds_minor_units': returned.get(currency, 0),
                 'net_cash_minor_units': None if undated_refunds.get(currency) else collected.get(currency, 0)-returned.get(currency, 0),
                 'undated_processed_refunds': undated_refunds.get(currency, 0),
                 'mrr_minor_units': None if unpriced[currency] else amount(mrr[currency]),
                 'arr_minor_units': None if unpriced[currency] else amount(mrr[currency]*12),
                 'unpriced_active_contracts': unpriced[currency],
                 'unpaid_invoice_face_value_minor_units': outstanding.get(currency, 0)}
                for currency in sorted(set(collected) | set(returned) | set(undated_refunds) | set(outstanding) | set(mrr) | set(unpriced))]
        response = page_response(request, rows, lambda row: row)
        response.data.update({'cash_period': {'start': start, 'end': end}, 'recurring_revenue_as_of': timezone.now(),
            'mrr_by_plan': [{'plan_id': plan, 'plan_name': name, 'currency': currency, 'mrr_minor_units': amount(value)}
                            for (plan, name, currency), value in sorted(plan_mrr.items())],
            'revenue_by_industry': list(payments.values('tenant__settings__industry', 'currency').annotate(amount_minor_units=Sum('amount')).order_by('currency', 'tenant__settings__industry')[:200]),
            'unavailable_metrics': ['historical_churn_rate', 'trial_conversion_rate']})
        return response
