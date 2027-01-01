"""Recover original receipt movement history against signed stock evidence."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from documents.models import Document
from inventory.models import StockBalance, StockItem, StockLocation, StockMovement
from inventory.warehouse_models import WarehouseLot

from .books_recovery import digest

MOVEMENT_FIELDS = (
    'branch_id', 'movement_number', 'date', 'movement_type', 'status', 'stock_item_id', 'client_id',
    'from_location_id', 'to_location_id', 'from_branch_id', 'to_branch_id', 'quantity', 'unit',
    'unit_cost', 'total_cost', 'document_id', 'reference_type', 'reference_id', 'reference_number',
    'is_reversed', 'original_movement_id', 'batch_number', 'serial_numbers', 'expiry_date',
)
BALANCE_FIELDS = (
    'branch_id', 'stock_item_id', 'location_id', 'client_id', 'quantity_on_hand', 'quantity_allocated',
    'quantity_available', 'quantity_on_order', 'average_cost', 'standard_cost', 'last_cost',
    'last_movement_date', 'last_movement_type', 'last_receipt_date', 'last_issue_date', 'is_finalized',
)
HISTORY_FIELDS = (
    'id', 'branch_id', 'stock_item_id', 'client_id', 'to_location_id', 'from_location_id', 'date',
    'movement_type', 'quantity', 'unit', 'unit_cost', 'total_cost', 'status', 'is_reversed', 'original_movement_id',
)


def movement_bucket(row):
    return row['branch_id'], row['stock_item_id'], row['to_location_id'] or row['from_location_id']


def receipt_movements(payload, identifier):
    return [row for row in payload['stock_movements'] if row.get('reference_type') == 'GRN' and row.get('reference_id') == identifier]


def recover_stock(tenant, payload, selected):
    from .workflow_record_recovery import require_fields, require_match, require_original

    if len(selected) > 1000:
        raise ValidationError('Select at most 1,000 receipt movements per recovery.')
    item_ids = {row['stock_item_id'] for row in selected}
    items = StockItem.objects.select_for_update().filter(tenant=tenant, pk__in=item_ids).order_by('pk')
    current_items = {str(item.pk): item for item in items}
    movements, balances, evidence = [], [], []
    missing = defaultdict(list)
    for row in selected:
        live = StockMovement.objects.filter(pk=row['id'], tenant=tenant)
        if live.exists():
            fields = tuple(name for name in MOVEMENT_FIELDS if name in row)
            require_match(live, row, fields, 'An original warehouse movement differs from the backup.')
            continue
        fields = require_fields(row, MOVEMENT_FIELDS)
        item = current_items.get(row['stock_item_id'])
        if (row['movement_type'] != 'GRN_RECEIPT' or row['status'] != 'POSTED'
                or any(row[field] for field in ('client_id', 'from_location_id', 'from_branch_id', 'to_branch_id',
                    'is_reversed', 'original_movement_id', 'batch_number', 'serial_numbers', 'expiry_date'))
                or not item or str(item.branch_id) != row['branch_id']
                or item.track_batch_numbers or item.track_serial_numbers or item.expiry_tracking
                or row['unit'] != item.base_unit or Decimal(row['quantity']) <= 0):
            raise ValidationError('Missing stock recovery supports untracked, posted inbound receipt movements in their original branch.')
        original_item = require_original(payload, 'stock_items', row['stock_item_id'])
        require_match(StockItem.objects.filter(tenant=tenant), original_item, ('branch_id', 'code', 'base_unit'),
                      'The original stock item is required.')
        if row['to_location_id']:
            location = require_original(payload, 'stock_locations', row['to_location_id'])
            require_match(StockLocation.objects.filter(tenant=tenant, branch_id=row['branch_id']), location,
                          ('branch_id', 'code', 'location_type'), 'The original receipt location is required.')
        if row['document_id']:
            require_match(Document.objects.filter(tenant=tenant), require_original(payload, 'document_register', row['document_id']),
                          ('checksum_sha256', 'size_bytes'), 'Restore the verified movement document first.')
        if StockMovement.objects.filter(pk=row['id']).exists() or StockMovement.objects.filter(
                tenant=tenant, branch_id=row['branch_id'], movement_number=row['movement_number']).exists():
            raise ValidationError('The stock movement ID or number is already in use.')
        missing[movement_bucket(row)].append(row)
        movements.append(StockMovement(tenant=tenant, id=row['id'], **fields))

    for (branch, item, location), missing_rows in missing.items():
        signed_balances = [row for row in payload['stock_balances'] if
            (row['branch_id'], row['stock_item_id'], row['location_id'], row['client_id']) == (branch, item, location, None)]
        if len(signed_balances) != 1:
            raise ValidationError('The signed snapshot must contain exactly one original warehouse balance.')
        balance = signed_balances[0]
        balance_values = require_fields(balance, BALANCE_FIELDS)
        if balance['is_finalized'] or any(str(lot['balance_id']) == balance['id'] for lot in payload.get('warehouse_lots', [])):
            raise ValidationError('Finalized or lot-managed balances require separate warehouse reconciliation.')
        live_balances = StockBalance.objects.select_for_update().filter(
            tenant=tenant, branch_id=branch, stock_item_id=item, location_id=location, client__isnull=True)
        existing = list(live_balances.values('id', *BALANCE_FIELDS)[:2])
        if existing and (len(existing) != 1 or digest(existing[0]) != digest({'id': balance['id'], **balance_values})):
            raise ValidationError('The live warehouse balance differs from the signed snapshot. Reconcile it before recovery.')
        if existing and WarehouseLot.objects.filter(balance_id=balance['id']).exists():
            raise ValidationError('The original warehouse balance now has lot history.')
        location_scope = Q(to_location_id=location) if location else Q(to_location__isnull=True, from_location__isnull=True)
        if location:
            location_scope |= Q(to_location__isnull=True, from_location_id=location)
        history = StockMovement.objects.filter(location_scope, tenant=tenant, branch_id=branch, stock_item_id=item,
            client__isnull=True, status='POSTED')
        signed_history = [require_fields(row, HISTORY_FIELDS) for row in payload['stock_movements']
            if row['status'] == 'POSTED' and not row['client_id'] and movement_bucket(row) == (branch, item, location)]
        missing_ids = {row['id'] for row in missing_rows}
        expected = sorted((row for row in signed_history if row['id'] not in missing_ids), key=lambda row: row['id'])
        if digest(list(history.order_by('pk').values(*HISTORY_FIELDS))) != digest(expected):
            raise ValidationError('Warehouse history changed since the snapshot or other movements are missing.')
        if not existing:
            if StockBalance.objects.filter(pk=balance['id']).exists():
                raise ValidationError('The original warehouse balance ID is already in use.')
            balances.append(StockBalance(tenant=tenant, id=balance['id'], **balance_values))
        evidence.append([balance, bool(existing), signed_history])

    return [(StockMovement, movements), (StockBalance, balances)], evidence, {
        'restored_stock_movement_count': len(movements), 'restored_stock_balance_count': len(balances),
        'existing_stock_movement_count': len(selected)-len(movements)}
