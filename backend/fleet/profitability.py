import uuid
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Membership
from accounts.permissions import HasTenantMembership
from config.branch_scope import scope_to_selected_branch, selected_branch_ids
from fleet_billing.serializers import TripCostCenterSerializer, TripProfitabilitySummarySerializer
from fleet_drivers.models import DriverScoreCard, DriverTripEarning
from fleet_fuel.models import FleetTollTransaction
from tenants.models import Tenant

from .models import (
    DockAppointment, FleetTrip, TripCostCenter, TripExpenseLine, TripProfitabilitySummary, TripRevenueLine,
)
from .route_profitability import (
    APPROVED_ACTUAL_LINE, SIGNED_TRIP_COST, convert_load, route_endpoints, route_key,
)


ZERO = Decimal('0.00')
CENT = Decimal('0.01')
TRIP = TripProfitabilitySummary.Period.TRIP
EDIT_ROLES = {Membership.Role.OWNER, Membership.Role.FLEET, Membership.Role.FINANCE}
REVENUE_FIELDS = {
    'freight': 'freight_revenue', 'detention': 'detention_revenue',
    'additional_services': 'additional_service_revenue',
}
EXPENSE_FIELDS = {
    'fuel': 'fuel_expense', 'toll': 'toll_expense', 'loading_unloading': 'loading_unloading_expense',
    'allowance': 'allowance_expense', 'permit': 'permit_expense', 'repair_maintenance': 'repair_maintenance_expense',
    'parking': 'parking_expense', 'commission': 'commission_expense', 'other': 'other_expense',
}
EXPENSE_CATEGORIES = dict(zip(
    ('FUEL', 'TOLL', 'LOADING', 'ALLOWANCE', 'PERMIT', 'REPAIR', 'PARKING', 'COMMISSION', 'OTHER'),
    EXPENSE_FIELDS.values(),
))
SUMMARY_METRICS = (
    'total_revenue', 'total_expense', 'gross_margin', 'margin_percentage',
    'revenue_per_km', 'expense_per_km', 'margin_per_km', 'fuel_efficiency_kmpl',
    'fuel_litres_total', 'fuel_cost_per_km', 'fuel_price_per_litre', 'fuel_efficiency_vs_expected_pct',
    'actual_load_quantity', 'capacity_utilization_pct', 'revenue_per_ton_km', 'toll_per_km',
    'toll_vs_expense_line_diff',
)


def nullable_string(value):
    return str(value) if value is not None else None


def ratio(numerator, denominator):
    return (numerator / denominator).quantize(CENT) if denominator and denominator > 0 else None


def margin_pct(margin, revenue):
    return ratio(margin * 100, revenue) or ZERO


class HasProfitabilityAccess(HasTenantMembership):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.membership.role != Membership.Role.DRIVER


class ProfitabilityFilters(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    period = serializers.ChoiceField(choices=TripProfitabilitySummary.Period.choices, required=False)
    vehicle_id = serializers.UUIDField(required=False)
    driver_id = serializers.UUIDField(required=False)
    customer_id = serializers.UUIDField(required=False)
    min_margin = serializers.DecimalField(max_digits=12, decimal_places=4, required=False)
    max_margin = serializers.DecimalField(max_digits=12, decimal_places=4, required=False)
    min_margin_threshold = serializers.DecimalField(max_digits=12, decimal_places=4, required=False)
    min_toll_per_km = serializers.DecimalField(max_digits=12, decimal_places=4, required=False)
    top_n = serializers.IntegerField(min_value=1, max_value=200, required=False)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, required=False)
    is_finalized = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if 'date_from' in attrs and 'date_to' in attrs and attrs['date_from'] > attrs['date_to']:
            raise ValidationError({'date_to': 'Choose a date on or after the start date.'})
        return attrs


class ProfitabilityView(APIView):
    permission_classes = [HasProfitabilityAccess]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        params = {key: value for key, value in request.query_params.items() if value != ''}
        serializer = ProfitabilityFilters(data=params)
        serializer.is_valid(raise_exception=True)
        self.filters = serializer.validated_data


def scoped_trips(request):
    return scope_to_selected_branch(FleetTrip.objects.filter(tenant=request.tenant), request)


def scoped_summaries(request):
    return scope_to_selected_branch(
        TripProfitabilitySummary.objects.filter(tenant=request.tenant), request, 'trip__branch',
    )


def locked_trip(request, trip_id):
    return get_object_or_404(
        scoped_trips(request).select_for_update(of=('self',))
        .select_related('vehicle', 'driver', 'transport_order__customer', 'branch'),
        pk=trip_id,
    )


def date_window(queryset, filters, start='period_start', end='period_end'):
    if 'date_from' in filters:
        queryset = queryset.filter(**{f'{start}__gte': filters['date_from']})
    if 'date_to' in filters:
        queryset = queryset.filter(**{f'{end}__lte': filters['date_to']})
    return queryset


def summary_for_trip(trip):
    origin, destination = route_endpoints(trip)
    start = timezone.localtime(trip.starts_at or trip.created_at).date()
    end = timezone.localtime(trip.ends_at).date() if trip.ends_at else start
    dimensions = {
        'vehicle': trip.vehicle, 'driver': trip.driver,
        'customer_id': trip.transport_order.customer_id if trip.transport_order_id else None,
        'origin': origin, 'destination': destination, 'lane_key': route_key(origin, destination),
    }
    summary, _ = TripProfitabilitySummary.objects.get_or_create(
        tenant_id=trip.tenant_id, trip=trip, defaults={**dimensions, 'period_start': start, 'period_end': end},
    )
    if not summary.is_finalized:
        if summary.period == TRIP:
            dimensions.update(period_start=start, period_end=end)
        for field, value in dimensions.items():
            setattr(summary, field, value)
    return summary


def set_load_metrics(summary, trip, distance):
    manifest = list(
        trip.manifest_items.filter(tenant_id=trip.tenant_id).exclude(status='CANCELLED')
        .order_by('created_at', 'pk').values_list('quantity', 'load_unit')
    )
    quantity, unit = None, ''
    if manifest:
        unit = manifest[0][1]
        amounts = [convert_load(amount, source, unit) if amount is not None else None for amount, source in manifest]
        if all(amount is not None for amount in amounts):
            quantity = sum(amounts, ZERO)
        elif len(manifest) == 1:
            quantity = manifest[0][0]
    elif trip.transport_order_id:
        quantity, unit = trip.transport_order.load_quantity, trip.transport_order.load_unit

    summary.actual_load_quantity = quantity
    summary.load_unit = unit if quantity is not None else ''
    capacity_load = convert_load(quantity, unit, trip.vehicle.capacity_unit) if quantity is not None else None
    tonnes = convert_load(quantity, unit, 'tonne') if quantity is not None else None
    summary.capacity_utilization_pct = (
        ratio(capacity_load * 100, trip.vehicle.capacity) if capacity_load is not None else None
    )
    summary.revenue_per_ton_km = ratio(summary.freight_revenue, tonnes * distance) if tonnes else None


def trip_tolls(trip):
    return FleetTollTransaction.objects.filter(tenant_id=trip.tenant_id, trip=trip).exclude(
        match_status=FleetTollTransaction.MatchStatus.IGNORED,
    )


def calculate_profitability(summary, trip, *, save=True):
    revenue_lines = trip.revenue_lines.filter(tenant_id=trip.tenant_id, **APPROVED_ACTUAL_LINE)
    expense_lines = trip.expense_lines.filter(tenant_id=trip.tenant_id, **APPROVED_ACTUAL_LINE)
    revenue = {
        row['category']: row['total'].quantize(CENT)
        for row in revenue_lines.order_by().values('category').annotate(total=Sum('amount'))
    }
    expenses = {
        row['category']: row['total'].quantize(CENT)
        for row in expense_lines.order_by().values('category').annotate(total=Sum(SIGNED_TRIP_COST))
    }
    summary.freight_revenue = revenue.pop(TripRevenueLine.Category.FREIGHT, ZERO)
    summary.detention_revenue = revenue.pop(TripRevenueLine.Category.DETENTION, ZERO)
    summary.additional_service_revenue = sum(revenue.values(), ZERO)
    summary.total_revenue = summary.freight_revenue + summary.detention_revenue + summary.additional_service_revenue
    for category, field in EXPENSE_CATEGORIES.items():
        setattr(summary, field, expenses.get(category, ZERO))
    summary.other_expense += sum((amount for category, amount in expenses.items() if category not in EXPENSE_CATEGORIES), ZERO)
    summary.total_expense = sum(expenses.values(), ZERO)

    # These allocations are displayed separately from the approved trip ledger.
    summary.driver_salary_expense = DriverTripEarning.objects.filter(
        tenant_id=trip.tenant_id, trip=trip,
    ).aggregate(total=Coalesce(Sum('amount'), ZERO))['total']
    summary.detention_cost = ZERO
    if trip.transport_order_id:
        appointments = DockAppointment.objects.filter(
            tenant_id=trip.tenant_id, order_id=trip.transport_order_id, status=DockAppointment.Status.COMPLETED,
            loading_started_at__isnull=False, loading_finished_at__isnull=False,
        )
        for appointment in appointments:
            if appointment.rate_snapshot:
                summary.detention_cost += (appointment.calculate_detention_hours() * appointment.rate_snapshot).quantize(CENT)

    distance = Decimal(trip.route_distance_m or 0) / 1000
    set_load_metrics(summary, trip, distance)
    litres = expense_lines.filter(category='FUEL', is_refund=False).aggregate(
        total=Coalesce(Sum('quantity_litres'), ZERO),
    )['total']
    summary.fuel_litres_total = litres if litres > 0 else None
    summary.fuel_efficiency_kmpl = ratio(distance, litres) if distance else None
    summary.fuel_cost_per_km = ratio(summary.fuel_expense, distance)
    summary.fuel_price_per_litre = ratio(summary.fuel_expense, litres)
    expected = trip.vehicle.expected_km_per_litre
    summary.fuel_efficiency_vs_expected_pct = (
        ratio((distance / litres - expected) * 100, expected)
        if summary.fuel_efficiency_kmpl is not None and expected and expected > 0 else None
    )
    tolls = trip_tolls(trip).aggregate(count=Count('pk'), total=Coalesce(Sum('amount'), ZERO))
    summary.toll_transactions_count = tolls['count']
    summary.toll_per_km = ratio(tolls['total'], distance) if tolls['count'] else None
    summary.toll_vs_expense_line_diff = (tolls['total'] - summary.toll_expense).quantize(CENT)
    summary.calculate_margin()
    summary.ledger_calculated_at = timezone.now()
    if save:
        summary.save()


def refresh_trip_profitability(trip):
    summary = summary_for_trip(trip)
    if not summary.is_finalized:
        calculate_profitability(summary, trip)
    return summary


def report_summaries(request, filters):
    """Populate missing or pre-ledger summaries for existing approved trips."""
    query = date_window(scoped_summaries(request), filters)
    if filters.get('period', TRIP) == TRIP and not filters.get('is_finalized'):
        missing = scoped_trips(request).filter(status=FleetTrip.Status.APPROVED).filter(
            Q(profitability_summary__isnull=True)
            | Q(profitability_summary__is_finalized=False, profitability_summary__ledger_calculated_at__isnull=True),
        )
        missing = missing.alias(
            report_start=TruncDate(Coalesce('starts_at', 'created_at')),
            report_end=TruncDate(Coalesce('ends_at', 'starts_at', 'created_at')),
        )
        for field in ('vehicle_id', 'driver_id'):
            if field in filters:
                missing = missing.filter(**{field: filters[field]})
        if 'customer_id' in filters:
            missing = missing.filter(transport_order__customer_id=filters['customer_id'])
        for trip_id in date_window(missing, filters, 'report_start', 'report_end').values_list('pk', flat=True).iterator():
            with transaction.atomic():
                trip = locked_trip(request, trip_id)
                summary = summary_for_trip(trip)
                if not summary.is_finalized and summary.ledger_calculated_at is None:
                    calculate_profitability(summary, trip)

    for name, field in (
        ('period', 'period'), ('vehicle_id', 'vehicle_id'), ('driver_id', 'driver_id'),
        ('customer_id', 'customer_id'), ('is_finalized', 'is_finalized'),
        ('min_margin', 'margin_percentage__gte'), ('max_margin', 'margin_percentage__lte'),
    ):
        if name in filters:
            query = query.filter(**{field: filters[name]})
    return query


def amount_fields(summary, fields):
    return {label: str(getattr(summary, field)) for label, field in fields.items()}


class TripProfitabilityDetail(ProfitabilityView):
    @transaction.atomic
    def get(self, request, trip_id):
        trip = locked_trip(request, trip_id)
        summary = refresh_trip_profitability(trip)
        if summary.is_finalized and request.query_params.get('refresh') == 'true':
            calculate_profitability(summary, trip, save=False)
        return Response({
            'trip_id': str(trip.pk), 'trip_number': trip.trip_number,
            'vehicle_reg': trip.vehicle.registration_number, 'driver_name': trip.driver.name,
            'customer_name': summary.customer.name if summary.customer_id else None,
            'origin': summary.origin, 'destination': summary.destination,
            'starts_at': trip.starts_at, 'ends_at': trip.ends_at,
            'distance_km': trip.route_distance_m / 1000 if trip.route_distance_m else None,
            'summary': {
                **{field: nullable_string(getattr(summary, field)) for field in SUMMARY_METRICS},
                'load_unit': summary.load_unit or None, 'toll_transactions_count': summary.toll_transactions_count,
            },
            'revenue_breakdown': amount_fields(summary, REVENUE_FIELDS),
            'expense_breakdown': {
                **amount_fields(summary, EXPENSE_FIELDS),
                'driver_salary': str(summary.driver_salary_expense), 'detention_cost': str(summary.detention_cost),
            },
            'revenue_lines': list(trip.revenue_lines.filter(tenant=request.tenant).values(
                'category', 'description', 'amount', 'is_estimated', 'status',
            )),
            'expense_lines': list(trip.expense_lines.filter(tenant=request.tenant).values(
                'category', 'description', 'amount', 'is_refund', 'is_estimated', 'status', 'incurred_at',
            )),
            'toll_transactions_total': str(trip_tolls(trip).aggregate(total=Coalesce(Sum('amount'), ZERO))['total']),
            'is_finalized': summary.is_finalized, 'finalized_at': summary.finalized_at,
        })


def page_response(rows, filters, serialize):
    page, size = filters.get('page', 1), min(filters.get('page_size', 50), 200)
    start = (page - 1) * size
    total = rows.count() if hasattr(rows, 'model') else len(rows)
    return Response({
        'results': [serialize(row) for row in rows[start:start + size]],
        'total': total, 'page': page, 'page_size': size, 'total_pages': (total + size - 1) // size,
    })


class TripProfitabilityList(ProfitabilityView):
    def get(self, request):
        ordering = request.query_params.get('ordering', '-period_start')
        if ordering.removeprefix('-') not in {
            'period_start', 'period_end', 'total_revenue', 'total_expense',
            'gross_margin', 'margin_percentage', 'created_at', 'updated_at',
        }:
            raise ValidationError({'ordering': 'Choose a supported profitability sort field.'})
        rows = report_summaries(request, self.filters).select_related(
            'trip', 'vehicle', 'driver', 'customer',
        ).order_by(ordering, 'pk')
        return page_response(rows, self.filters, self.serialize)

    @staticmethod
    def serialize(summary):
        return {
            'id': str(summary.pk), 'trip_id': str(summary.trip_id), 'trip_number': summary.trip.trip_number,
            'period': summary.period, 'period_start': summary.period_start, 'period_end': summary.period_end,
            'vehicle_reg': summary.vehicle.registration_number, 'driver_name': summary.driver.name,
            'customer_name': summary.customer.name if summary.customer_id else None,
            'origin': summary.origin, 'destination': summary.destination,
            **{field: nullable_string(getattr(summary, field)) for field in SUMMARY_METRICS},
            'load_unit': summary.load_unit or None, 'toll_transactions_count': summary.toll_transactions_count,
            'is_finalized': summary.is_finalized,
        }


GROUP_FIELDS = {
    'vehicle': ('vehicle_id', 'vehicle__registration_number'),
    'driver': ('driver_id', 'driver__name'),
    'customer': ('customer_id', 'customer__name'),
    'lane': ('lane_key', 'lane_key'),
    'branch': ('trip__branch_id', 'trip__branch__name'),
}
TOTAL_FIELDS = {
    'total_revenue': Sum('total_revenue', default=ZERO),
    'total_expense': Sum('total_expense', default=ZERO),
    'gross_margin_total': Sum('gross_margin', default=ZERO),
    'trip_count': Count('pk'),
}
AVERAGE_METRICS = (
    'revenue_per_km', 'expense_per_km', 'capacity_utilization_pct', 'fuel_efficiency_kmpl',
    'fuel_cost_per_km', 'fuel_price_per_litre',
)


def grouped_summaries(summaries, *dimensions):
    return summaries.values(*dimensions).annotate(
        **TOTAL_FIELDS,
        distance_m=Sum('trip__route_distance_m', default=0),
        total_fuel_litres=Sum('fuel_litres_total'),
        **{f'avg_{metric}': Avg(metric) for metric in AVERAGE_METRICS},
    )


def grouped_financials(row):
    revenue, margin = row['total_revenue'], row['gross_margin_total']
    return {
        'trip_count': row['trip_count'],
        'total_revenue': str(revenue), 'total_expense': str(row['total_expense']),
        'gross_margin': str(margin), 'margin_percentage': str(margin_pct(margin, revenue)),
    }


class TripProfitabilityAggregate(ProfitabilityView):
    def get(self, request):
        period = self.filters.setdefault('period', TRIP)
        group_by = request.query_params.get('group_by', 'vehicle')
        if group_by not in GROUP_FIELDS:
            raise ValidationError({'group_by': 'Choose vehicle, driver, customer, lane, or branch.'})
        id_field, name_field = GROUP_FIELDS[group_by]
        rows = grouped_summaries(report_summaries(request, self.filters), *dict.fromkeys((id_field, name_field)))
        results = [{
            **grouped_financials(row),
            'group_id': str(row[id_field]) if row[id_field] else None,
            'group_name': row[name_field] or 'Unknown',
            'total_distance_km': str(Decimal(row['distance_m']) / 1000),
            **{f'avg_{metric}': str(row[f'avg_{metric}'] or ZERO) for metric in AVERAGE_METRICS},
            'total_fuel_litres': str(row['total_fuel_litres'] or ZERO),
        } for row in rows.order_by('-gross_margin_total', id_field)]
        centers = center_rows(request, self.filters, group_by.upper())
        return Response({
            'group_by': group_by, 'period': period, 'aggregates': results,
            'top_cost_centers': [serialize_center(center) for center in sorted(
                centers, key=lambda center: center.gross_margin, reverse=True,
            )[:20]],
        })


class TripProfitabilityConcentration(ProfitabilityView):
    def get(self, request):
        period = self.filters.setdefault('period', TRIP)
        top_n = self.filters.get('top_n', 10)
        threshold = self.filters.get('min_margin_threshold', Decimal('10'))
        query = report_summaries(request, self.filters)
        totals = query.aggregate(**TOTAL_FIELDS)
        revenue = totals['total_revenue']
        margin = totals['gross_margin_total']

        def concentration_rows(fields, describe):
            rows = query.values(*fields).annotate(**TOTAL_FIELDS).order_by('-total_revenue', *fields)
            return [{
                **describe(row), **grouped_financials(row),
                'revenue_share_pct': str(margin_pct(row['total_revenue'], revenue)),
                'is_low_margin': margin_pct(row['gross_margin_total'], row['total_revenue']) < threshold,
            } for row in rows]

        customers = concentration_rows(
            ('customer_id', 'customer__name'),
            lambda row: {'customer_id': nullable_string(row['customer_id']), 'customer_name': row['customer__name'] or 'Unknown'},
        )
        lanes = concentration_rows(('lane_key',), lambda row: {'lane_key': row['lane_key'] or 'Unknown'})
        low_customers = [row for row in customers if row['is_low_margin']]
        low_lanes = [row for row in lanes if row['is_low_margin']]

        def share(rows, count):
            return margin_pct(sum((Decimal(row['total_revenue']) for row in rows[:count]), ZERO), revenue)

        flags = []
        if customers and share(customers, 1) > 30:
            flags.append({
                'type': 'HIGH_CUSTOMER_CONCENTRATION', 'severity': 'HIGH',
                'message': f"{customers[0]['customer_name']} accounts for {share(customers, 1)}% of revenue.",
            })
        if share(customers, 5) > 70:
            flags.append({
                'type': 'HIGH_TOP5_CONCENTRATION', 'severity': 'MEDIUM',
                'message': f"The top five customers account for {share(customers, 5)}% of revenue.",
            })
        for kind, rows in [('customers', low_customers), ('lanes', low_lanes)]:
            if rows:
                flags.append({
                    'type': f'LOW_MARGIN_{kind.upper()}', 'severity': 'MEDIUM',
                    'message': f'{len(rows)} {kind} below {threshold}% margin.',
                    kind: [row['customer_name' if kind == 'customers' else 'lane_key'] for row in rows],
                })
        return Response({
            'period': period, 'date_from': self.filters.get('date_from'), 'date_to': self.filters.get('date_to'),
            'total_trips': totals['trip_count'], 'total_revenue': str(revenue), 'total_gross_margin': str(margin),
            'overall_margin_percentage': str(margin_pct(margin, revenue)),
            'concentration': {
                **{f'top_{count}_customer_revenue_share_pct': str(share(customers, count)) for count in (3, 5, 10)},
                'top_n_customer_revenue_share_pct': str(share(customers, top_n)),
                'top_n_lane_revenue_share_pct': str(share(lanes, top_n)),
            },
            'top_customers': customers[:top_n], 'top_lanes': lanes[:top_n],
            'low_margin_customers': low_customers[:top_n], 'low_margin_lanes': low_lanes[:top_n], 'risk_flags': flags,
        })


class TripProfitabilityDriverLaneView(ProfitabilityView):
    def get(self, request):
        period = self.filters.setdefault('period', TRIP)
        rows = list(grouped_summaries(report_summaries(request, self.filters), 'driver_id', 'driver__name', 'lane_key'))
        scorecards = {}
        if selected_branch_ids(request) is None:
            query = DriverScoreCard.objects.filter(
                tenant=request.tenant, driver_id__in={row['driver_id'] for row in rows},
                period='MONTHLY' if period == TRIP else period,
            ).order_by('-period_start', 'pk')
            for card in query:
                scorecards.setdefault(card.driver_id, {
                    key: nullable_string(getattr(card, key)) for key in (
                        'overall_score', 'rating', 'safety_score', 'on_time_delivery_rate', 'fuel_efficiency_kmpl',
                    )
                })
        results = []
        for row in rows:
            distance = Decimal(row['distance_m']) / 1000
            results.append({
                **grouped_financials(row), 'driver_id': str(row['driver_id']), 'driver_name': row['driver__name'],
                'lane_key': row['lane_key'] or 'Unknown', 'total_distance_km': str(distance),
                'revenue_per_km': nullable_string(ratio(row['total_revenue'], distance)),
                'cost_per_km': nullable_string(ratio(row['total_expense'], distance)),
                'margin_per_km': nullable_string(ratio(row['gross_margin_total'], distance)),
                'avg_fuel_efficiency_kmpl': nullable_string(row['avg_fuel_efficiency_kmpl']),
                'avg_capacity_utilization_pct': nullable_string(row['avg_capacity_utilization_pct']),
                'total_fuel_litres': nullable_string(row['total_fuel_litres']),
                'scorecard': scorecards.get(row['driver_id']),
            })
        sort_field = {
            'revenue': 'total_revenue', 'trips': 'trip_count', 'efficiency': 'avg_fuel_efficiency_kmpl',
        }.get(request.query_params.get('sort_by'), 'margin_percentage')
        results.sort(key=lambda row: Decimal(row[sort_field] or 0), reverse=True)
        drivers, lanes = defaultdict(list), defaultdict(list)
        for row in results:
            drivers[row['driver_id']].append(row)
            lanes[row['lane_key']].append(row)
        driver_summary = []
        for driver_id, driver_rows in drivers.items():
            revenue = sum(Decimal(row['total_revenue']) for row in driver_rows)
            expense = sum(Decimal(row['total_expense']) for row in driver_rows)
            margin = sum(Decimal(row['gross_margin']) for row in driver_rows)
            driver_summary.append({
                'driver_id': driver_id, 'driver_name': driver_rows[0]['driver_name'],
                'lanes_served': [row['lane_key'] for row in driver_rows], 'lane_count': len(driver_rows),
                'total_trips': sum(row['trip_count'] for row in driver_rows),
                'total_revenue': str(revenue), 'total_expense': str(expense), 'gross_margin': str(margin),
                'margin_percentage': str(margin_pct(margin, revenue)), 'scorecard': driver_rows[0]['scorecard'],
            })
        driver_summary.sort(key=lambda row: Decimal(row['margin_percentage']), reverse=True)
        return Response({
            'period': period, 'date_from': self.filters.get('date_from'), 'date_to': self.filters.get('date_to'),
            'total_driver_lane_combinations': len(results), 'driver_lane_profitability': results,
            'driver_summary': driver_summary,
            'top_performer_per_lane': {
                lane: sorted(lane_rows, key=lambda row: Decimal(row['margin_percentage']), reverse=True)[:3]
                for lane, lane_rows in lanes.items()
            },
        })


def center_dimensions(summary):
    types = TripCostCenter.CostCenterType
    yield types.VEHICLE, summary.vehicle_id, summary.vehicle.registration_number
    yield types.DRIVER, summary.driver_id, summary.driver.name
    if summary.customer_id:
        yield types.CUSTOMER, summary.customer_id, summary.customer.name
    if summary.trip.branch_id:
        yield types.BRANCH, summary.trip.branch_id, summary.trip.branch.name
    origin, destination = summary.origin, summary.destination
    lane = route_key(origin, destination)
    if lane:
        yield types.LANE, uuid.uuid5(uuid.NAMESPACE_DNS, lane), f'{origin} → {destination}'[:180]


def center_totals(summaries, center_type=None):
    groups = defaultdict(list)
    names = {}
    for summary in summaries:
        for kind, center_id, name in center_dimensions(summary):
            if not center_type or kind == center_type:
                key = kind, center_id, summary.period_start, summary.period_end
                groups[key].append(summary)
                names[key] = name
    for key, trips in groups.items():
        revenue = sum(trip.total_revenue for trip in trips)
        expense = sum(trip.total_expense for trip in trips)
        margin = revenue - expense
        ranked = sorted(trips, key=lambda trip: (trip.gross_margin, str(trip.trip_id)))

        def breakdown(fields):
            return {label: str(sum(getattr(trip, field) for trip in trips)) for label, field in fields.items()}

        def trip_results(rows):
            return [{
                'trip_id': str(trip.trip_id), 'margin': str(trip.gross_margin),
                'margin_pct': str(trip.margin_percentage),
            } for trip in rows]

        yield key, {
            'cost_center_name': names[key], 'trip_count': len(trips),
            'total_distance_km': (Decimal(sum(trip.trip.route_distance_m or 0 for trip in trips)) / 1000).quantize(CENT),
            'total_revenue': revenue, 'total_expense': expense, 'gross_margin': margin,
            'margin_percentage': margin_pct(margin, revenue),
            'revenue_breakdown': breakdown(REVENUE_FIELDS),
            'expense_breakdown': breakdown({**EXPENSE_FIELDS, 'driver_salary': 'driver_salary_expense', 'detention_cost': 'detention_cost'}),
            'top_profitable_trips': trip_results([trip for trip in reversed(ranked[-10:]) if trip.gross_margin > 0]),
            'top_loss_trips': trip_results([trip for trip in ranked[:10] if trip.gross_margin < 0]),
        }


def finalized_rows(query):
    return query.filter(is_finalized=True).select_related('vehicle', 'driver', 'customer', 'trip__branch')


def center_rows(request, filters, center_type=None):
    summaries = date_window(finalized_rows(scoped_summaries(request)), filters)
    centers = {}
    if selected_branch_ids(request) is None:
        stored = date_window(TripCostCenter.objects.filter(tenant=request.tenant), filters)
        if center_type:
            stored = stored.filter(cost_center_type=center_type)
        for center in stored:
            centers[center.cost_center_type, center.cost_center_id, center.period_start, center.period_end] = center
    for key, totals in center_totals(summaries.iterator(), center_type):
        kind, center_id, start, end = key
        if kind == TripCostCenter.CostCenterType.LANE:
            # The old writer keyed lanes using the raw, case-sensitive label.
            for old_key, old_center in list(centers.items()):
                if old_key == key or old_key[0] != kind or old_key[2:] != (start, end):
                    continue
                origin, separator, destination = old_center.cost_center_name.partition(' → ')
                if separator and uuid.uuid5(uuid.NAMESPACE_DNS, route_key(origin, destination)) == center_id:
                    centers.pop(old_key)
        center = centers.get(key)
        if center is None:
            center = TripCostCenter(
                id=uuid.uuid5(request.tenant.pk, f'{kind}:{center_id}:{start}:{end}'),
                tenant=request.tenant, cost_center_type=kind, cost_center_id=center_id, period_start=start, period_end=end,
            )
            centers[key] = center
        for field, value in totals.items():
            setattr(center, field, value)
    return sorted(centers.values(), key=lambda center: (center.period_start, center.gross_margin, center.pk), reverse=True)


def serialize_center(center):
    return {
        'id': str(center.pk), 'cost_center_type': center.cost_center_type,
        'cost_center_id': str(center.cost_center_id), 'cost_center_name': center.cost_center_name,
        'cost_center_code': center.cost_center_code, 'period_start': center.period_start, 'period_end': center.period_end,
        'trip_count': center.trip_count, 'total_distance_km': str(center.total_distance_km),
        'total_revenue': str(center.total_revenue), 'total_expense': str(center.total_expense),
        'gross_margin': str(center.gross_margin), 'margin_percentage': str(center.margin_percentage),
        'revenue_breakdown': center.revenue_breakdown, 'expense_breakdown': center.expense_breakdown,
        'top_profitable_trips': center.top_profitable_trips, 'top_loss_trips': center.top_loss_trips,
    }


class TripCostCenterList(ProfitabilityView):
    def get(self, request):
        return page_response(center_rows(request, self.filters, request.query_params.get('type')), self.filters, serialize_center)


def finalize_profitability(summary, user):
    # Serialize updates across trips that share a cost center and date window.
    Tenant.objects.select_for_update(no_key=True).get(pk=summary.tenant_id)
    calculate_profitability(summary, summary.trip, save=False)
    summary.is_finalized = True
    summary.finalized_at = timezone.now()
    summary.finalized_by = user
    summary.save()
    query = finalized_rows(TripProfitabilitySummary.objects.filter(
        tenant_id=summary.tenant_id, period_start=summary.period_start, period_end=summary.period_end,
    ))
    affected = {(kind, center_id) for kind, center_id, _ in center_dimensions(summary)}
    for (kind, center_id, start, end), totals in center_totals(query.iterator()):
        if (kind, center_id) in affected:
            TripCostCenter.objects.update_or_create(
                tenant_id=summary.tenant_id, cost_center_type=kind, cost_center_id=center_id,
                period_start=start, period_end=end, defaults=totals,
            )


class TripProfitabilityFinalize(ProfitabilityView):
    @transaction.atomic
    def post(self, request, trip_id):
        if request.membership.role not in EDIT_ROLES:
            raise PermissionDenied('Only fleet managers or finance can finalize profitability.')
        summary = summary_for_trip(locked_trip(request, trip_id))
        if summary.is_finalized:
            return Response({'error': 'Profitability already finalized'}, status=400)
        finalize_profitability(summary, request.user)
        return Response({'message': 'Profitability finalized successfully', 'finalized_at': summary.finalized_at})


class LegacyTripProfitability(ProfitabilityView):
    def get(self, request, trip_id):
        summary = get_object_or_404(scoped_summaries(request), trip_id=trip_id)
        return Response(TripProfitabilitySummarySerializer(summary).data)

    @transaction.atomic
    def post(self, request, trip_id):
        if request.membership.role not in EDIT_ROLES | {Membership.Role.APPROVER}:
            raise PermissionDenied('Fleet edit permission required.')
        trip = locked_trip(request, trip_id)
        if TripProfitabilitySummary.objects.filter(trip=trip).exists():
            return Response({'error': 'Profitability summary already exists'}, status=409)
        payload = request.data.copy()
        payload.update({
            'trip_id': trip.pk, 'vehicle_id': trip.vehicle_id, 'driver_id': trip.driver_id,
            'customer_id': trip.transport_order.customer_id if trip.transport_order_id else None,
        })
        serializer = TripProfitabilitySummarySerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        summary = serializer.save(tenant=request.tenant)
        return Response(TripProfitabilitySummarySerializer(summary).data, status=201)


class LegacyTripProfitabilityAction(ProfitabilityView):
    @transaction.atomic
    def post(self, request, trip_id, action):
        if request.membership.role not in EDIT_ROLES | {Membership.Role.APPROVER}:
            raise PermissionDenied('Fleet edit permission required.')
        if action not in ('calculate', 'finalize'):
            return Response({'error': 'Unknown action'}, status=404)
        summary = summary_for_trip(locked_trip(request, trip_id))
        if action == 'finalize':
            if summary.is_finalized:
                return Response({'error': 'Already finalized'}, status=409)
            finalize_profitability(summary, request.user)
        elif not summary.is_finalized:
            calculate_profitability(summary, summary.trip)
        return Response(TripProfitabilitySummarySerializer(summary).data)


class LegacyTripCostCenters(ProfitabilityView):
    def get(self, request):
        rows = center_rows(request, self.filters, request.query_params.get('cost_center_type'))
        return Response(TripCostCenterSerializer(rows, many=True).data)

    @transaction.atomic
    def post(self, request):
        if request.membership.role not in EDIT_ROLES | {Membership.Role.APPROVER}:
            raise PermissionDenied('Fleet edit permission required.')
        if selected_branch_ids(request) is not None:
            raise PermissionDenied('Company-wide cost center permission required.')
        serializer = TripCostCenterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data['period_end'] < data['period_start']:
            raise ValidationError({'period_end': 'Choose a date on or after the start date.'})
        Tenant.objects.select_for_update(no_key=True).get(pk=request.tenant.pk)
        key = {field: data[field] for field in ('cost_center_type', 'cost_center_id', 'period_start', 'period_end')}
        if TripCostCenter.objects.filter(tenant=request.tenant, **key).exists():
            return Response({'error': 'Cost center already exists for this period'}, status=409)
        serializer.save(tenant=request.tenant)
        return Response(serializer.data, status=201)


class TripProfitabilityTollAnalysis(ProfitabilityView):
    def get(self, request):
        trips = scoped_trips(request)
        branches = selected_branch_ids(request)
        tolls = FleetTollTransaction.objects.filter(tenant=request.tenant).exclude(
            match_status=FleetTollTransaction.MatchStatus.IGNORED,
        )
        if branches is not None:
            tolls = tolls.filter(Q(trip__in=trips) | Q(trip__isnull=True, vehicle__branch_id__in=branches))
        tolls = date_window(tolls, self.filters, 'transaction_time__date', 'transaction_time__date')
        plaza_rows = tolls.values('toll_plaza').annotate(
            count=Count('pk'), total=Sum('amount'), average=Avg('amount'),
        ).order_by('-total', 'toll_plaza')[:20]
        totals = tolls.aggregate(
            count=Count('pk'), total=Sum('amount', default=ZERO),
            unmatched_count=Count('pk', filter=Q(match_status=FleetTollTransaction.MatchStatus.UNMATCHED)),
            unmatched_total=Sum('amount', filter=Q(match_status=FleetTollTransaction.MatchStatus.UNMATCHED), default=ZERO),
        )
        expense_lines = TripExpenseLine.objects.filter(
            tenant=request.tenant, trip__in=trips, category=TripExpenseLine.Category.TOLL, **APPROVED_ACTUAL_LINE,
        )
        expense_total = date_window(expense_lines, self.filters, 'incurred_at', 'incurred_at').aggregate(
            total=Sum(SIGNED_TRIP_COST, default=ZERO),
        )['total']
        diff = (totals['total'] - expense_total).quantize(CENT)
        lanes = self.lane_results(trips, tolls)
        corridors = [lane for lane in lanes if lane['toll_per_km'] is not None][:10]
        missing = sum((Decimal(lane['estimated_missing_toll_amount']) for lane in lanes), ZERO)
        return Response({
            'period': self.filters.get('period', 'MONTHLY'),
            'date_from': self.filters.get('date_from'), 'date_to': self.filters.get('date_to'),
            'summary': {
                'total_toll_transactions': totals['count'], 'total_toll_amount': str(totals['total']),
                'unmatched_toll_transactions': totals['unmatched_count'], 'unmatched_toll_amount': str(totals['unmatched_total']),
                'expense_line_toll_total': str(expense_total), 'reconciliation_diff': str(diff),
                'reconciliation_note': 'Recorded toll transactions minus approved net toll expenses.',
            },
            'expensive_corridors': corridors, 'all_lanes': lanes,
            'toll_plaza_breakdown': [{
                'toll_plaza': row['toll_plaza'], 'transaction_count': row['count'], 'total_amount': str(row['total']),
                'avg_amount': str(row['average']),
            } for row in plaza_rows],
            'toll_leakage': {
                'total_trips_without_tolls': sum(lane['trips_without_tolls'] for lane in lanes),
                'estimated_missing_toll_amount': str(missing),
            },
            'recommendations': self.recommendations(corridors, totals['unmatched_count'], missing, diff),
        })

    def lane_results(self, trips, tolls):
        linked = defaultdict(list)
        for row in tolls.exclude(trip_id=None).values('trip_id', 'toll_plaza').annotate(total=Sum('amount')):
            linked[row['trip_id']].append(row)
        completed = trips.filter(status__in=(FleetTrip.Status.COMPLETED, FleetTrip.Status.APPROVED))
        completed = completed.alias(report_date=TruncDate(Coalesce('starts_at', 'created_at')))
        inside = date_window(completed, self.filters, 'report_date', 'report_date')
        # Include out-of-window trips only if a linked transaction falls in the window.
        eligible = trips.filter(Q(pk__in=inside.values('pk')) | Q(pk__in=tolls.values('trip_id')))
        lanes = {}
        for trip in eligible.select_related('transport_order').iterator():
            origin, destination = route_endpoints(trip)
            key = route_key(origin, destination)
            if not key:
                continue
            lane = lanes.setdefault(key, {
                'lane_key': key, 'origin': origin, 'destination': destination, 'trip_count': 0,
                'trips_with_tolls': 0, 'trips_without_tolls': 0, 'distance': ZERO,
                'total': ZERO, 'plazas': defaultdict(lambda: ZERO),
            })
            trip_tolls = linked.get(trip.pk, [])
            lane['trip_count'] += 1
            lane['trips_with_tolls' if trip_tolls else 'trips_without_tolls'] += 1
            lane['distance'] += Decimal(trip.route_distance_m or 0) / 1000
            for row in trip_tolls:
                lane['total'] += row['total']
                lane['plazas'][row['toll_plaza']] += row['total']

        results = []
        threshold = self.filters.get('min_toll_per_km')
        for lane in lanes.values():
            total, distance = lane.pop('total'), lane.pop('distance')
            per_km = ratio(total, distance)
            if threshold is not None and (per_km is None or per_km < threshold):
                continue
            observed = total / lane['trips_with_tolls'] if lane['trips_with_tolls'] else ZERO
            results.append({
                'toll_plaza_breakdown': {name: str(amount) for name, amount in lane.pop('plazas').items()},
                **lane, 'total_toll_amount': str(total.quantize(CENT)), 'total_distance_km': str(distance),
                'avg_toll_per_trip': str(ratio(total, lane['trip_count'])), 'toll_per_km': nullable_string(per_km),
                'estimated_missing_toll_amount': str((observed * lane['trips_without_tolls']).quantize(CENT)),
            })
        return sorted(results, key=lambda row: (Decimal(row['toll_per_km'] or '-Infinity'), row['lane_key']), reverse=True)

    @staticmethod
    def recommendations(corridors, unmatched, missing, difference):
        recommendations = []
        if corridors and Decimal(corridors[0]['toll_per_km']) > 0:
            lane = corridors[0]
            recommendations.append({
                'type': 'EXPENSIVE_CORRIDOR', 'severity': 'HIGH',
                'message': f"{lane['lane_key']} has the highest toll cost at ₹{lane['toll_per_km']} per km.",
            })
        for condition, kind, message in (
            (unmatched, 'UNMATCHED_TOLLS', f'{unmatched} toll transactions need a trip match.'),
            (missing > 0, 'TOLL_LEAKAGE', f'An estimated ₹{missing} in tolls may be missing.'),
            (difference, 'TOLL_RECONCILIATION', f'Toll transactions and approved toll expenses differ by ₹{abs(difference)}.'),
        ):
            if condition:
                recommendations.append({'type': kind, 'severity': 'MEDIUM', 'message': message})
        return recommendations
