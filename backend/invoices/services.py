"""Reconciliation coordinator service.

Coordinates reconciliation across internal, bank, GST, and TDS domains.
"""

from decimal import Decimal
from django.utils import timezone

from invoices.models import UnifiedReconciliation


class ReconciliationCoordinator:
    """Coordinates reconciliation across multiple domains for an invoice."""

    @staticmethod
    def reconcile_invoice(invoice, user=None):
        """Run full reconciliation pipeline for an invoice.

        Args:
            invoice: Invoice instance
            user: User who initiated the reconciliation (optional)

        Returns:
            dict with reconciliation results for each domain
        """
        results = {
            'internal': ReconciliationCoordinator._reconcile_internal(invoice),
            'bank': ReconciliationCoordinator._reconcile_bank(invoice),
            'gst': ReconciliationCoordinator._reconcile_gst(invoice),
            'tds': ReconciliationCoordinator._reconcile_tds(invoice),
        }

        # This row summarizes INTERNAL reconciliation only. Other domains remain
        # separate evidence and cannot be represented by transient model attributes.
        completed = results['internal']['status'] == 'completed'
        UnifiedReconciliation.objects.update_or_create(
            tenant=invoice.tenant, invoice=invoice,
            defaults={'reconciliation_type': UnifiedReconciliation.ReconciliationType.INTERNAL,
                      'status': 'COMPLETED' if completed else 'DISCREPANCY',
                      'resolved_at': timezone.now() if completed else None},
        )

        return results

    @staticmethod
    def _reconcile_internal(invoice):
        """Reconcile internal invoice totals.

        Validates that taxable_total + gst_total - tds_total == invoice_total
        within the 0.02 tolerance.
        """
        calculated = invoice.taxable_total + invoice.gst_total - invoice.tds_total
        difference = calculated - invoice.invoice_total
        abs_diff = abs(difference)

        if abs_diff <= Decimal('0.02'):
            status = 'completed'
            suggestions = ['Invoice totals are reconciled within tolerance']
        elif invoice.status in {'APPROVED', 'PAYMENT_READY', 'EXPORTED'} and invoice.financial_locked_at:
            status = 'problematic'
            suggestions = ['Invoice is financially locked; review tax calculations']
        else:
            status = 'needs_attention'
            suggestions = ['Review and adjust invoice total or tax calculations']

        return {
            'calculated': calculated,
            'invoice_total': invoice.invoice_total,
            'difference': difference,
            'abs_difference': abs_diff,
            'status': status,
            'suggestions': suggestions,
        }

    @staticmethod
    def _reconcile_bank(invoice):
        """Read invoice allocations backed by reconciled bank evidence, never tax profiles."""
        from django.db.models import Sum
        from payments.models import PaymentAllocation
        from phase3.models import BankTransaction

        allocations = PaymentAllocation.objects.filter(
            tenant_id=invoice.tenant_id, branch_id=invoice.branch_id, invoice=invoice,
            payment__tenant_id=invoice.tenant_id, payment__branch_id=invoice.branch_id,
            payment__vendor_id=invoice.vendor_id, payment__cancelled_at__isnull=True,
        ).select_related('payment')
        confirmed = Decimal('0')
        for allocation in allocations:
            payment = allocation.payment
            allocated = PaymentAllocation.objects.filter(payment=payment).aggregate(total=Sum('amount'))['total'] or Decimal('0')
            if allocated > payment.amount:
                continue
            evidence = BankTransaction.objects.filter(
                tenant_id=invoice.tenant_id, branch_id=invoice.branch_id,
                statement__tenant_id=invoice.tenant_id, statement__branch_id=invoice.branch_id,
                payment=payment, status=BankTransaction.Status.RECONCILED,
                reconciled_at__isnull=False, reviewed_by__isnull=False,
            )
            if evidence.count() == 1 and abs(evidence.get().amount) == payment.amount:
                confirmed += allocation.amount
        completed = invoice.invoice_total > 0 and abs(confirmed - invoice.invoice_total) <= Decimal('0.02')
        return {
            'status': 'completed' if completed else 'needs_attention' if confirmed else 'pending',
            'suggestions': ['Allocated payments have reconciled bank evidence'] if completed else ['Review bank statements and invoice payment allocations'],
            'confirmed_amount': str(confirmed),
        }

    @staticmethod
    def _reconcile_gst(invoice):
        """Check GST reconciliation status for the invoice.

        Reviews GST filing and input/output tax matching.
        """
        suggestions = ['Review GST filing and input/output tax matching']
        try:
            # Import fleet GST reconciliation models
            from fleet.models import GSTReconciliation, GSTReconciliationConfig

            # Get GST configuration for this tenant
            try:
                gst_config = GSTReconciliationConfig.objects.get(tenant=invoice.tenant)
            except GSTReconciliationConfig.DoesNotExist:
                gst_config = None

            # Try to find GST reconciliation records for this invoice
            if gst_config:
                # Look for GST reconciliation linked to this invoice
                gst_rec = GSTReconciliation.objects.filter(
                    tenant=invoice.tenant,
                    invoice=invoice
                ).order_by('-created_at').first()

                if gst_rec:
                    status = gst_rec.status
                    # Map fleet GST status to reconciliation status
                    status_map = {
                        'PENDING': 'pending',
                        'MATCHED': 'completed',
                        'PARTIAL': 'needs_attention',
                        'MISMATCH': 'needs_attention',
                        'MANUAL_REVIEW': 'needs_attention',
                        'RESOLVED': 'completed',
                    }
                    resolved_status = status_map.get(status, 'unknown')
                    suggestions = [f'GST reconciliation: {status_map.get(status, status)} - {gst_rec.reconciliation_type}']
                    return {
                        'status': resolved_status,
                        'suggestions': suggestions,
                        'gst_rec_id': str(gst_rec.pk) if gst_rec else None,
                    }
                else:
                    # No GST reconciliation records found yet
                    freq = str(gst_config.fetch_frequency_hours) if gst_config else '6'
                    suggestions = [f'No GST reconciliation records found. Auto-fetch every {freq} hours']
                    return {
                        'status': 'pending',
                        'suggestions': suggestions,
                    }
            else:
                # No GST config set up yet
                suggestions = ['GST configuration not set up for this tenant']
                return {
                    'status': 'pending',
                    'suggestions': suggestions,
                }

        except ImportError:
            # Fleet models not available - fallback to placeholder
            suggestions = ['Review GST filing and input/output tax matching']
            return {
                'status': 'unknown',
                'suggestions': suggestions,
            }
        except Exception as e:
            return {
                'status': 'error',
                'suggestions': ['Unable to check GST reconciliation'],
                'error': str(e),
            }

    @staticmethod
    def _reconcile_tds(invoice):
        """Check TDS reconciliation status for the invoice.

        Reviews TDS deductions and verification.
        """
        suggestions = ['Review TDS deductions and verification']
        try:
            # Import fleet TDS automation models
            from fleet.models import TDSReconciliation, VendorTDSProfile

            # Try to find TDS reconciliation records for this vendor
            try:
                vendor_tds_profile = VendorTDSProfile.objects.get(tenant=invoice.tenant, vendor=invoice.vendor)
                # Get the latest TDS reconciliation for this vendor profile
                tds_rec = TDSReconciliation.objects.filter(
                    tenant=invoice.tenant,
                    vendor_tds_profile=vendor_tds_profile
                ).order_by('-created_at').first()

                if tds_rec:
                    status = tds_rec.status
                    # Map fleet TDS status to reconciliation status
                    status_map = {
                        'MATCHED': 'completed',
                        'PARTIAL': 'needs_attention',
                        'MISMATCH': 'needs_attention',
                        'MISSING_IN_BOOKS': 'needs_attention',
                        'MISSING_IN_26AS': 'needs_attention',
                        'PENDING': 'pending',
                    }
                    resolved_status = status_map.get(status, 'unknown')
                    suggestions = [f'TDS reconciliation: {status_map.get(status, status)} - {tds_rec.get_status_display()}']
                    return {
                        'status': resolved_status,
                        'suggestions': suggestions,
                        'tds_rec_id': str(tds_rec.pk) if tds_rec else None,
                    }
                else:
                    # No TDS reconciliation records found yet
                    suggestions = ['No TDS reconciliation records found for this vendor']
                    return {
                        'status': 'pending',
                        'suggestions': suggestions,
                    }
            except Exception:
                # Vendor may not have TDS profile set up yet
                suggestions = ['Vendor TDS profile not configured']
                return {
                    'status': 'pending',
                    'suggestions': suggestions,
                }

        except ImportError:
            # Fleet models not available - fallback to placeholder
            suggestions = ['Review TDS deductions and verification']
            return {
                'status': 'unknown',
                'suggestions': suggestions,
            }
        except Exception as e:
            return {
                'status': 'error',
                'suggestions': ['Unable to check TDS reconciliation'],
                'error': str(e),
            }
