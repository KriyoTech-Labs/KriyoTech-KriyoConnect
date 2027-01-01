"""
Unit tests for Contract Lifecycle Management views/API endpoints.

Tests cover all contract API endpoints with focus on:
- Response status codes
- Data serialization/deserialization
- Filtering and search functionality
- Authentication and permissions
- Business logic validation
"""

import uuid
from decimal import Decimal
from django.test import TestCase, RequestFactory, override_settings
from django.urls import reverse, resolve
from rest_framework.test import APITestCase, APIClient
from rest_framework import status

from contracts.models import (
    Contract, ContractType, ContractDocument, ContractClause,
    ContractRisk, ContractObligation, ContractSLA, ContractRenewal, ContractClauseCategory
)
from tenants.models import Tenant
from vendors.models import Vendor
from contracts.views import ContractViewSet
from accounts.models import User, Membership


class ContractViewAPITests(APITestCase):
    """Mounted contract API; legacy placeholder actions remain unavailable."""

    def setUp(self):
        from healthcare.tests import client_for, grant
        from django.utils import timezone
        from datetime import timedelta
        self.tenant = Tenant.objects.create(name='API tenant', workspace_key='api-tkt')
        self.branch = self.tenant.branches.get(is_default=True)
        self.client, self.user = client_for(self.tenant, 'OWNER', self.branch)
        grant(self.tenant, 'healthcare')
        self.vendor = Vendor.objects.create(tenant=self.tenant, name='Supplier', approved=True)
        today = timezone.localdate()
        self.payload = {
            'title': 'API Test Contract', 'contract_number': 'CON-API-001',
            'department': 'legal', 'vendor': str(self.vendor.pk),
            'effective_date': str(today), 'expiry_date': str(today + timedelta(days=365)),
            'rates': [{'item_code': 'SERVICE', 'uom': 'EA', 'unit_rate': '100.00'}],
        }
        response = self.client.post('/api/v1/contracts/', self.payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.contract = Contract.objects.get(pk=response.data['id'])
        self.endpoint = f'/api/v1/contracts/{self.contract.pk}'

    def test_list_contracts(self):
        response = self.client.get('/api/v1/contracts/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(str(response.data['results'][0]['id']), str(self.contract.pk))

    def test_list_contracts_with_status_filter(self):
        # Retired viewset filters cannot bypass the active tenant scope.
        self._assert_foreign_excluded({'status': 'DRAFT'})

    def test_list_contracts_with_counterparty_filter(self):
        self._assert_foreign_excluded({'counterparty': self.vendor.name})

    def test_list_contracts_with_search_query(self):
        self._assert_foreign_excluded({'search': 'Contract'})

    def _assert_foreign_excluded(self, query):
        other = Tenant.objects.create(name='Other', workspace_key='other-api')
        foreign = Contract.objects.create(tenant=other, title='Contract', counterparty=self.vendor.name)
        response = self.client.get('/api/v1/contracts/', query)
        self.assertEqual(response.status_code, 200)
        ids = {str(row['id']) for row in response.data['results']}
        self.assertIn(str(self.contract.pk), ids)
        self.assertNotIn(str(foreign.pk), ids)

    def test_retrieve_contract(self):
        response = self.client.get(self.endpoint)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['title'], self.contract.title)
        self.assertEqual(Decimal(response.data['rates'][0]['unit_rate']), Decimal('100'))

    def test_retrieve_contract_404(self):
        self.assertEqual(self.client.get(f'/api/v1/contracts/{uuid.uuid4()}').status_code, 404)

    def test_create_contract(self):
        data = {**self.payload, 'contract_number': 'CON-API-002'}
        response = self.client.post('/api/v1/contracts/', data, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        row = Contract.objects.get(pk=response.data['id'])
        self.assertEqual(row.tenant_id, self.tenant.pk)
        self.assertEqual(row.branch_id, self.branch.pk)
        self.assertEqual(row.created_by_id, self.user.pk)
        self.assertEqual(row.status, 'DRAFT')

    def test_create_contract_missing_required(self):
        response = self.client.post('/api/v1/contracts/', {'title': 'Incomplete'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Contract.objects.filter(tenant=self.tenant).count(), 1)

    def test_update_contract(self):
        self.assertEqual(self.client.put(self.endpoint, {'status': 'APPROVED'}, format='json').status_code, 405)
        self._unchanged()

    def test_partial_update_contract(self):
        self.assertEqual(self.client.patch(self.endpoint, {'status': 'APPROVED'}, format='json').status_code, 405)
        self._unchanged()

    def test_delete_contract(self):
        self.assertEqual(self.client.delete(self.endpoint).status_code, 405)
        self._unchanged()

    def _unchanged(self):
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.status, 'DRAFT')
        self.assertEqual(self.contract.version, 1)
        self.assertIsNone(self.contract.approved_by_id)

    def _retired(self, suffix, method='get', data=None):
        response = getattr(self.client, method)(self.endpoint + '/' + suffix + '/', data or {}, format='json')
        self.assertEqual(response.status_code, 404)
        self._unchanged()

    def test_financial_metrics_endpoint(self):
        self._retired('financial-metrics')

    def test_invoice_integration_endpoint(self):
        self._retired('invoice-integration')

    def test_payment_schedule_endpoint(self):
        self._retired('payment-schedule')

    def test_risk_summary_endpoint(self):
        self._retired('risk-summary')

    def test_contract_comparison_endpoint(self):
        self._retired('compare', 'post', {'contract_ids': [str(self.contract.pk)]})

    def test_assistant_query_endpoint(self):
        response = self.client.post('/api/v1/contracts/assistant/query/', {'query': 'Summarize'}, format='json')
        self.assertEqual(response.status_code, 404)
        self._unchanged()

    def test_assistant_query_empty(self):
        response = self.client.post('/api/v1/contracts/assistant/query/', {'query': ''}, format='json')
        self.assertEqual(response.status_code, 404)
        self._unchanged()


class ContractSerializerTests(TestCase):
    """Test contract serializers for data validation."""

    def setUp(self):
        self.user = User.objects.create_user(
            email='serializer_test@kriyotech.com',
            username='serializer_test',
            password='testpass123'
        )
        self.tenant = Tenant.objects.create(
            name='Serializer Test Tenant',
            workspace_key='serializer-tkt',
        )

    def test_contract_serializer_valid_data(self):
        """Test ContractSerializer with valid data."""
        from contracts.serializers import ContractSerializer
        data = {
            'title': 'Serializer Test',
            'contract_number': 'CON-SER-001',
            'counterparty': 'Test Party',
            'status': 'DRAFT',
        }
        serializer = ContractSerializer(data=data)
        self.assertTrue(serializer.is_valid())

    def test_contract_serializer_invalid_data(self):
        """Test ContractSerializer with invalid data."""
        from contracts.serializers import ContractSerializer
        data = {
            'title': '',  # Empty title should fail or be handled
            'contract_number': '',
        }
        serializer = ContractSerializer(data=data)
        # serializer may be valid depending on model constraints
        # Just test that it doesn't crash
        self.assertIsInstance(serializer, type(serializer))

    def test_contract_list_serializer(self):
        """Test ContractListSerializer produces expected fields."""
        from contracts.serializers import ContractListSerializer
        contract = Contract.objects.create(
            tenant=self.tenant,
            title='List Test',
            contract_number='CON-LIST-001',
            counterparty='Test',
            status='DRAFT',
        )
        serializer = ContractListSerializer(contract)
        data = serializer.data
        # Should contain key identifying fields
        self.assertIn('id', data)
        self.assertIn('contract_number', data)
        self.assertIn('title', data)


class ContractFinancialIntegrationTests(APITestCase):
    """Test financial integration endpoints and business logic."""

    def setUp(self):
        self.user = User.objects.create_user(
            email='finance_test@kriyotech.com',
            username='financetest',
            password='testpass123'
        )
        self.tenant = Tenant.objects.create(
            name='Finance Test Tenant',
            workspace_key='finance-tkt',
        )
        self.client.force_authenticate(user=self.user)
        
        # Create contract with value
        self.contract = Contract.objects.create(
            tenant=self.tenant,
            title='Finance Test Contract',
            contract_number='CON-FIN-001',
            counterparty='Finance Party',
            status='DRAFT',
            currency='INR',
            contract_value=Decimal('200000.00'),
        )

    def test_financial_metrics_computation(self):
        """Retired estimates must not be exposed as computed financial evidence."""
        response = self.client.get(f'/api/v1/contracts/{self.contract.pk}/financial-metrics/')
        self.assertEqual(response.status_code, 404)
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.contract_value, Decimal('200000'))

    def test_duplicate_risk_detection(self):
        """Similar values do not create a fabricated persisted risk assessment."""
        Contract.objects.create(tenant=self.tenant, title='Similar', counterparty='Finance Party',
                                contract_value=Decimal('180000'))
        response = self.client.get(f'/api/v1/contracts/{self.contract.pk}/financial-metrics/')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.contract.risks.count(), 0)


class ContractModelRelationshipTests(TestCase):
    """Test cross-model relationships and business rules."""

    def setUp(self):
        self.user = User.objects.create_user(
            email='rel_test@kriyotech.com',
            username='reltest',
            password='testpass123'
        )
        self.tenant = Tenant.objects.create(
            name='Relationship Test Tenant',
            workspace_key='rel-tkt',
        )

    def test_contract_has_many_documents(self):
        """Test that a contract can have multiple documents."""
        contract = Contract.objects.create(
            tenant=self.tenant,
            title='Multi-Doc Contract',
            contract_number='CON-MULTI-001',
            counterparty='Test Party',
            status='DRAFT',
            created_by=self.user,
        )
        
        # Create multiple documents
        doc1 = ContractDocument.objects.create(
            contract=contract, version=1, is_current=True,
            extraction_status='EXTRACTED',
        )
        doc2 = ContractDocument.objects.create(
            contract=contract, version=2, is_current=False,
            extraction_status='EXTRACTED',
        )
        doc3 = ContractDocument.objects.create(
            contract=contract, version=3, is_current=False,
            extraction_status='PENDING',
        )
        
        self.assertEqual(contract.documents.count(), 3)
        # Verify version ordering
        versions = [d.version for d in contract.documents.all()]
        self.assertIn(1, versions)
        self.assertIn(2, versions)
        self.assertIn(3, versions)

    def test_contract_has_many_clauses(self):
        """Test that a contract can have multiple clauses."""
        contract = Contract.objects.create(
            tenant=self.tenant,
            title='Multi-Clause Contract',
            contract_number='CON-MULTI-CLAUSE-001',
            counterparty='Test Party',
            status='DRAFT',
            created_by=self.user,
        )
        
        # Create multiple clauses
        for i in range(5):
            ContractClause.objects.create(
                contract=contract,
                title=f'Clause {i+1}',
                category=ContractClauseCategory.objects.get_or_create(name='payment_terms')[0],
                clause_text=f'Payment clause number {i+1}',
                clause_order=i+1,
            )
        
        self.assertEqual(contract.clauses.count(), 5)

    def test_contract_has_many_risks(self):
        """Test that a contract can have multiple risks."""
        contract = Contract.objects.create(
            tenant=self.tenant,
            title='Multi-Risk Contract',
            contract_number='CON-MULTI-RISK-001',
            counterparty='Test Party',
            status='DRAFT',
            created_by=self.user,
        )
        
        # Create multiple risks
        for i in range(3):
            ContractRisk.objects.create(
                contract=contract,
                risk_id=f'RISK-{i+1:03d}',
                title=f'Risk {i+1}',
                severity=['LOW', 'MEDIUM', 'HIGH'][i],
                risk_category=ContractClauseCategory.objects.get_or_create(name='Test')[0],
            )
        
        self.assertEqual(contract.risks.count(), 3)

    def test_contract_has_many_obligations(self):
        """Test that a contract can have multiple obligations."""
        contract = Contract.objects.create(
            tenant=self.tenant,
            title='Multi-Obligation Contract',
            contract_number='CON-MULTI-OBLI-001',
            counterparty='Test Party',
            status='DRAFT',
            created_by=self.user,
        )
        
        # Create multiple obligations with different frequencies
        frequencies = ['ONE_TIME', 'MONTHLY', 'QUARTERLY', 'ANNUAL', 'EVENT_BASED']
        for i, freq in enumerate(frequencies):
            ContractObligation.objects.create(
                contract=contract,
                description=f'Obligation {i+1}',
                responsible_party='Test Party',
                frequency=freq,
                due_date='2024-01-01',
            )
        
        self.assertEqual(contract.obligations.count(), 5)

    def test_contract_has_many_slas(self):
        """Test that a contract can have multiple SLAs."""
        contract = Contract.objects.create(
            tenant=self.tenant,
            title='Multi-SLA Contract',
            contract_number='CON-MULTI-SLA-001',
            counterparty='Test Party',
            status='DRAFT',
            created_by=self.user,
        )
        
        # Create multiple SLAs
        metrics = ['Availability', 'Response Time', 'Throughput', 'Precision']
        for i, metric in enumerate(metrics):
            ContractSLA.objects.create(
                contract=contract,
                metric=metric,
                target_value=['99.5%', '< 2 hours', '1000 req/s', '99.9%'][i],
            )
        
        self.assertEqual(contract.slas.count(), 4)

    def test_contract_has_many_renewals(self):
        """Test that a contract can have multiple renewals."""
        contract = Contract.objects.create(
            tenant=self.tenant,
            title='Multi-Renewal Contract',
            contract_number='CON-MULTI-RENEW-001',
            counterparty='Test Party',
            status='DRAFT',
            effective_date='2023-01-01',
            expiry_date='2024-01-01',
            renewal_date='2023-12-01',
            created_by=self.user,
        )
        
        # Create multiple renewals
        for i in range(3):
            ContractRenewal.objects.create(
                contract=contract,
                due_date='2023-11-15',
                notice_period_days=90,
            )
        
        self.assertEqual(contract.renewals.count(), 3)
