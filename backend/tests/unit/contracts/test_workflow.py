"""Contract lifecycle through the mounted API; no fabricated OCR/AI results."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from contracts.models import Contract, ContractStatus, ContractVersion
from healthcare.tests import client_for, grant
from tenants.models import Tenant
from vendors.models import Vendor


class FullContractLifecycleTest(APITestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name='Lifecycle', workspace_key='lifecycle')
        self.branch = self.tenant.branches.get(is_default=True)
        self.client, self.user = client_for(self.tenant, 'OWNER', self.branch)
        self.finance, self.checker = client_for(self.tenant, 'FINANCE', self.branch)
        grant(self.tenant, 'healthcare')
        self.vendor = Vendor.objects.create(tenant=self.tenant, name='Supplier', approved=True)
        today = timezone.localdate()
        self.payload = {
            'title': 'Lifecycle contract', 'contract_number': 'LIFE-001',
            'vendor': str(self.vendor.pk), 'department': 'legal',
            'effective_date': str(today), 'expiry_date': str(today + timedelta(days=365)),
            'rates': [{'item_code': 'SERVICE', 'uom': 'EA', 'unit_rate': '100'}],
        }

    def create_contract(self):
        response = self.client.post('/api/v1/contracts/', self.payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return Contract.objects.get(pk=response.data['id'])

    def test_complete_contract_lifecycle_with_analysis(self):
        """Approval and amendment retain independent review and immutable base evidence.

        Legacy synthetic AI assertions are superseded by the persisted terms workflow.
        """
        row = self.create_contract()
        endpoint = f'/api/v1/contracts/{row.pk}'
        self.assertEqual(self.client.post(endpoint, {'action': 'SUBMIT', 'version': 1}, format='json').status_code, 200)
        self.assertEqual(self.client.post(endpoint, {'action': 'APPROVE', 'version': 2}, format='json').status_code, 403)
        approved = self.finance.post(endpoint, {'action': 'APPROVE', 'version': 2}, format='json')
        self.assertEqual(approved.status_code, 200, approved.data)
        row.refresh_from_db()
        self.assertEqual(row.status, ContractStatus.APPROVED)
        self.assertEqual(row.approved_by_id, self.checker.pk)
        from audit.models import AuditLog
        self.assertEqual(row.version, 3)
        self.assertEqual(AuditLog.objects.filter(tenant=self.tenant, object_id=str(row.pk),
                                               action__in=['contract.submit', 'contract.approve']).count(), 2)
        self.assertEqual(self.finance.post(endpoint, {'action': 'APPROVE', 'version': 2}, format='json').status_code, 400)
        amendment = self.client.post(endpoint + '/amendments', {
            'base_version': row.version, 'effective_date': str(timezone.localdate() + timedelta(days=1)),
            'expiry_date': str(timezone.localdate() + timedelta(days=400)),
            'reason': 'Revised service rate', 'evidence_reference': 'SIGNED-001',
            'rates': [{'item_code': 'SERVICE', 'uom': 'EA', 'unit_rate': '110'}],
        }, format='json')
        self.assertEqual(amendment.status_code, 201, amendment.data)
        amendment_url = endpoint + f"/amendments/{amendment.data['id']}"
        self.assertEqual(self.client.post(amendment_url, {'action': 'SUBMIT', 'version': 1}, format='json').status_code, 200)
        self.assertEqual(self.client.post(amendment_url, {'action': 'APPROVE', 'version': 2}, format='json').status_code, 403)
        self.assertEqual(self.finance.post(amendment_url, {'action': 'APPROVE', 'version': 2}, format='json').status_code, 200)
        self.assertEqual(str(row.rates.get().unit_rate), '100.000000')

    def test_contract_lifecycle_minimal(self):
        row = self.create_contract()
        response = self.client.get(f'/api/v1/contracts/{row.pk}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['status'], 'DRAFT')
        self.assertEqual(self.client.get('/api/v1/contracts/').data['count'], 1)
        self.assertEqual(row.versions.count(), 0)
        other = Tenant.objects.create(name='Foreign', workspace_key='foreign-lifecycle')
        stranger, _ = client_for(other, 'OWNER')
        grant(other, 'healthcare')
        self.assertEqual(stranger.get(f'/api/v1/contracts/{row.pk}').status_code, 404)
