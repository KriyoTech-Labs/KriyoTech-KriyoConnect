"""Explicitly reviewed ERP export fields and tenant-owned private files."""
from base64 import b64encode
from hashlib import sha256
from pathlib import PurePosixPath
import re

from django.apps import apps
from rest_framework.exceptions import ValidationError

from partners.context import current_schema

BINARY_LIMIT = 8 * 1024 * 1024

# Each dataset declares its ownership path and the linked tenant records it exposes.
DATASETS = {
    'hr_departments': ('hr.HRDepartment', 'tenant', 'name is_active', {}),
    'hr_designations': ('hr.HRDesignation', 'tenant', 'name is_active', {}),
    'hr_employees': ('hr.HREmployee', 'tenant',
        'employee_code first_name middle_name last_name work_email job_title employment_type work_location '
        'department designation department_ref_id designation_ref_id manager_id joining_date status',
        {'department_ref': True, 'designation_ref': True, 'manager': True}),
    'hr_attendance': ('hr.HRAttendance', 'tenant', 'employee_id attendance_date check_in_at check_out_at status', {'employee': False}),
    'hr_leave_requests': ('hr.HRLeaveRequest', 'tenant', 'employee_id leave_type_id start_date end_date deducted_days status decided_at',
        {'employee': False, 'leave_type': False}),
    'hr_leave_types': ('hr.HRLeaveType', 'tenant', 'name', {}),
    'hr_payroll_runs': ('hr.HRPayrollRun', 'tenant',
        'period_month period_year currency status employee_count total_base_salary total_earnings total_deductions total_tax '
        'total_net_pay processed_at locked_at', {}),
    'hr_payroll_statements': ('hr.HRPayrollStatement', 'tenant',
        'payroll_run_id employee_id employee_code_snapshot employee_name_snapshot base_salary gross_earnings total_deductions total_tax net_pay',
        {'payroll_run': False, 'employee': False}),
    'hr_tax_declarations': ('hr.HRTaxDeclaration', 'tenant',
        'employee_id financial_year category declared_amount approved_amount proof_original_filename proof_media_type proof_checksum_sha256 '
        'proof_size_bytes status', {'employee': False}),
    'hr_reimbursements': ('hr.HRReimbursementClaim', 'tenant', 'employee_id category expense_date amount currency status decided_at', {'employee': False}),
    'hr_reimbursement_receipts': ('hr.HRReimbursementReceipt', 'tenant',
        'claim_id original_filename media_type checksum_sha256 size_bytes', {'claim': False}),
    'hr_employee_documents': ('hr.HREmployeeDocument', 'tenant',
        'employee_id document_type original_filename media_type checksum_sha256 size_bytes', {'employee': False}),
    'fleet_vehicles': ('fleet_vehicles.FleetVehicle', 'tenant',
        'branch_id registration_number make_model vehicle_type capacity_unit capacity powertrain_type ownership_type status', {'branch': True}),
    'fleet_trips': ('fleet_trips.FleetTrip', 'tenant',
        'branch_id vehicle_id trip_number load_state customer_reference origin destination starts_at ends_at pickup_at loaded_at delivery_at status',
        {'branch': True, 'vehicle': False}),
    'fleet_maintenance_work_orders': ('fleet_vehicles.FleetMaintenanceWorkOrder', 'tenant',
        'branch_id vehicle_id description due_odometer_km trigger_odometer_km status starts_at ends_at workshop approved_at closed_at',
        {'branch': True, 'vehicle': False}),
    'fleet_incidents': ('fleet_vehicles.Incident', 'tenant',
        'vehicle_id trip_id incident_number incident_type severity status occurred_at reported_at resolved_at towing_cost repair_cost_actual',
        {'vehicle': False, 'trip': True}),
    'fleet_incident_attachments': ('fleet_vehicles.IncidentAttachment', 'tenant', 'incident_id file_type created_at', {'incident': False}),
    'fleet_drivers': ('fleet_drivers.FleetDriver', 'tenant',
        'branch_id name reference_code status licence_class licence_issued_on licence_expires_on date_of_joining '
        'assigned_vehicle_id assigned_branch_id is_compliant', {'branch': True, 'assigned_vehicle': True, 'assigned_branch': True}),
    'fleet_compliance_documents': ('fleet_compliance.FleetVehicleDocument', 'tenant',
        'branch_id vehicle_id document_id kind document_number issued_on expires_on', {'branch': True, 'vehicle': False, 'document': False}),
    'fleet_transport_orders': ('fleet_billing.TransportOrder', 'tenant',
        'branch_id order_number customer_id origin destination pickup_due_at delivery_due_at required_vehicle_type '
        'load_quantity load_unit agreed_amount customer_reference status', {'branch': True, 'customer': False}),
    'fleet_transport_invoices': ('fleet_billing.TransportInvoice', 'tenant',
        'customer_id order_id trip_id invoice_number invoice_date due_date amount taxable_amount gst_rate cgst_amount sgst_amount igst_amount '
        'is_rcm status issued_at', {'customer': False, 'order': True, 'trip': True}),
    'fleet_transport_collections': ('fleet_billing.TransportCollection', 'tenant',
        'source_account_id currency invoice_id amount received_date method reference', {'source_account': True, 'invoice': False}),
    'fleet_fuel_purchases': ('fleet_fuel.FleetFuelCardTransaction', 'tenant',
        'vehicle_id driver_id transaction_id station_name fuel_type quantity_litres rate_per_litre gross_amount discount_amount '
        'tax_amount net_amount transaction_datetime vehicle_odometer_km match_status', {'vehicle': True, 'driver': True}),
    'fleet_ev_sessions': ('fleet_ev.EVChargingSession', 'tenant',
        'vehicle_id trip_id session_id session_start session_end energy_delivered_kwh initial_soc_pct final_soc_pct energy_cost '
        'session_fee total_cost currency status', {'vehicle': False, 'trip': True}),
    'fleet_insurance_claims': ('fleet_insurance.InsuranceClaim', 'tenant',
        'policy_id vehicle_id driver_id trip_id claim_number claim_type incident_date estimated_loss assessed_loss '
        'claim_amount approved_amount settled_amount status', {'policy': False, 'vehicle': True, 'driver': True, 'trip': True}),
    'fleet_location_samples': ('fleet_tracking.FleetTripLocationSample', 'tenant',
        'trip_id source_provider latitude longitude accuracy_m speed_kmh heading_degrees ignition_on captured_at received_at', {'trip': False}),
    'fleet_route_snapshots': ('fleet_tracking.FleetRouteSnapshot', 'tenant',
        'trip_id version provider route_fingerprint route_path distance_m duration_seconds destination generated_at', {'trip': False}),
    'fleet_cold_chain_shipments': ('fleet_cold_chain.ColdChainShipment', 'tenant',
        'trip_id shipment_number commodity_category commodity_name batch_number lot_number quantity unit temp_min_required '
        'temp_max_required humidity_min_required humidity_max_required loaded_at departed_at delivered_at status is_compliant', {'trip': True}),
    'fleet_cold_chain_readings': ('fleet_cold_chain.ColdChainTemperatureReading', 'tenant',
        'shipment_id temperature_celsius humidity_percent is_excursion excursion_type excursion_duration_minutes recorded_at',
        {'shipment': True}),
    'fleet_cold_chain_excursions': ('fleet_cold_chain.ColdChainExcursion', 'tenant',
        'shipment_id started_at ended_at duration_minutes max_temp_during min_temp_during severity status affected_quantity '
        'estimated_loss_value product_disposition resolved_at', {'shipment': False}),
    'fleet_maintenance_predictions': ('fleet_predictive.MaintenancePrediction', 'tenant',
        'vehicle_id component severity status model_name model_version confidence_score predicted_failure_date recommended_action '
        'estimated_cost actual_failure_date', {'vehicle': False}),
    'fleet_hired_trucks': ('fleet_market_truck.MarketTruck', 'tenant',
        'owner_id vehicle_number make_model vehicle_type capacity capacity_unit ownership_type status',
        {'owner': False}),
    'fleet_hire_settlements': ('fleet_market_truck.MarketTruckTripSettlement', 'tenant',
        'owner_id truck_id trip_id settlement_number settlement_type status period_start period_end gross_revenue total_deductions '
        'advance_recovery net_payable generated_at paid_at', {'owner': False, 'truck': True, 'trip': True}),
    'fleet_marketplace_loads': ('fleet_marketplace.FreightLoad', 'tenant',
        'load_number load_type commodity weight_kg volume_cbm origin destination pickup_from pickup_to delivery_by '
        'required_vehicle_type budget_freight payment_terms_days status linked_trip_id', {'linked_trip': True}),
    'fleet_marketplace_contracts': ('fleet_marketplace.LoadContract', 'tenant',
        'contract_number load_id agreed_freight payment_terms_days advance_percentage advance_amount status activated_at completed_at',
        {'load': False}),
    'commercial_leads': ('commercial.Lead', 'tenant', 'branch_id title company_name contact_name email phone stage', {'branch': True}),
    'commercial_quotations': ('commercial.Quotation', 'lead__tenant',
        'lead_id reference title company_name contact_name email valid_until terms total status sent_at decided_at', {}),
    'commercial_quotation_lines': ('commercial.QuotationLine', 'quotation__lead__tenant',
        'quotation_id position description quantity unit_price amount', {}),
    'bank_statements': ('phase3.BankStatement', 'tenant', 'branch_id source_account_id filename content_hash currency imported_at', {'branch': True, 'source_account': True}),
    'supplier_statements': ('phase3.SupplierStatement', 'tenant', 'branch_id vendor_id filename content_hash imported_at', {'branch': True, 'vendor': True}),
    'supplier_statement_lines': ('phase3.SupplierStatementLine', 'tenant',
        'statement_id line_number transaction_date reference description amount status target_type target_id', {'statement': False}),
    'bank_transactions': ('phase3.BankTransaction', 'tenant',
        'branch_id statement_id transaction_date description reference amount status reconciled_at revision', {'branch': True, 'statement': False}),
    'settlement_source_accounts': ('settlements.SourceAccount', 'tenant', 'branch_id name kind provider currency active', {'branch': True}),
    'settlement_imports': ('settlements.ImportBatch', 'account__tenant',
        'account_id filename content_hash status row_count created_at reviewed_at', {}),
    'settlement_records': ('settlements.SettlementRecord', 'account__tenant',
        'account_id record_type external_id currency gross fees fee_tax refunds adjustments net amount expected_date settled_date reverses_id',
        {'reverses__account': True}),
    'rule_reconciliations': ('rule_reconciliation.RuleReconciliation', 'tenant',
        'branch_id invoice_id document_type document_id status approval_status rules_version run_number approved_at rejected_at',
        {'branch': True, 'invoice': True}),
    'rule_reconciliation_runs': ('rule_reconciliation.RuleRun', 'tenant',
        'branch_id reconciliation_id run_number status rules_version started_at completed_at', {'branch': True, 'reconciliation': False}),
    'rule_reconciliation_results': ('rule_reconciliation.RuleResult', 'tenant',
        'run_id rule_code status severity expected actual difference tolerance message', {'run': False}),
    'matching_results': ('matching.MatchResult', 'tenant',
        'branch_id invoice_id run_number outcome rules_version created_at', {'branch': True, 'invoice': False}),
    'invoice_approval_history': ('approvals.Approval', 'tenant',
        'branch_id invoice_id invoice_version approver_id decision method decided_at', {'branch': True, 'invoice': False}),
    'reconciliation_sessions': ('reconciliation.ReconciliationSession', 'tenant',
        'branch_id name scope status rules_version started_at completed_at', {'branch': True}),
    'reconciliation_matches': ('reconciliation.ReconciliationMatch', 'tenant',
        'branch_id session_id invoice_id purchase_order_id grn_id payment_id outcome method confidence decision decision_at invoice_version',
        {'branch': True, 'session': False, 'invoice': True, 'purchase_order': True, 'grn': True, 'payment': True}),
    'reconciliation_match_items': ('reconciliation.ReconciliationMatchItem', 'tenant',
        'match_id field_name expected actual difference status source', {'match': False}),
    'contract_documents': ('contracts.ContractDocument', 'contract__tenant',
        'contract_id filename media_type checksum_sha256 size_bytes version is_current extraction_status uploaded_at', {}),
    'contract_amendments': ('contracts.ContractAmendment', 'contract__tenant',
        'contract_id base_version version status effective_date expiry_date rates reason evidence_reference approved_at', {}),
    'contract_versions': ('contracts.ContractVersion', 'contract__tenant',
        'contract_id version change_notes created_at', {}),
    'contract_parties': ('contracts.ContractParty', 'contract__tenant',
        'contract_id party_order name role vendor_id email phone address is_primary', {'vendor': True}),
    'contract_obligations': ('contracts.ContractObligation', 'contract__tenant',
        'contract_id description responsible_party start_date due_date frequency completion_status reminder_configured '
        'reminder_interval_days escalation_configured escalation_interval_days', {}),
    'contract_rates': ('contracts.ContractRate', 'contract__tenant', 'contract_id item_code uom unit_rate', {}),
    'health_patients': ('healthcare.HealthcarePatient', 'branch__tenant', 'branch_id department reference encrypted_details active', {}),
    'health_encounters': ('healthcare.HealthcareEncounter', 'branch__tenant',
        'branch_id department patient_id kind bed_id admitted_at discharged_at reference',
        {'patient__branch': False}),
    'health_patient_invoices': ('healthcare.HospitalPatientInvoice', 'branch__tenant',
        'branch_id department patient_id encounter_id reference issued_on due_on currency subtotal tax_amount total status journal_id',
        {'patient__branch': False, 'encounter__branch': False, 'journal': True}),
    'health_insurance_providers': ('healthcare.InsuranceProvider', 'tenant', 'code name kind active', {}),
    'health_insurance_policies': ('healthcare.InsurancePolicy', 'branch__tenant',
        'branch_id department insurer_id tpa_id member_reference policy_reference valid_from valid_until preauthorization_required',
        {'insurer': False, 'tpa': True}),
    'health_insurance_claims': ('healthcare.InsuranceClaim', 'policy__branch__tenant',
        'policy_id source_reference service_date billed_amount contractual_deduction claimed_amount preauthorized_amount status version', {}),
    'health_cashless_cases': ('healthcare.CashlessCase', 'branch__tenant',
        'branch_id patient_id encounter_id policy_id reference currency status coverage_status coverage_limit coverage_expires_on '
        'invoice_id claim_id insurer_amount invoice_total',
        {'patient__branch': False, 'encounter__branch': False, 'policy__branch': False, 'invoice__branch': True, 'claim__policy__branch': True}),
    'health_claim_documents': ('healthcare.ClaimDocument', 'claim__policy__branch__tenant',
        'claim_id filename media_type size_bytes checksum_sha256 reference kind created_at', {}),
    'health_cashless_documents': ('healthcare.CashlessDocument', 'branch__tenant',
        'case_id branch_id department filename media_type size_bytes checksum_sha256 reference kind', {'case__branch': False}),
    'health_clinical_documents': ('healthcare.HospitalClinicalDocument', 'branch__tenant',
        'patient_id encounter_id branch_id department filename media_type size_bytes checksum_sha256 reference',
        {'patient__branch': False, 'encounter__branch': False}),
    'product_offline_receipts': ('admin_console.ProductOfflineReceipt', 'tenant',
        'payment_id product reference payment_date receipt_number filename media_type size_bytes checksum_sha256', {'payment': False}),
    'support_attachments': ('admin_console.PlatformSupportAttachment', 'ticket__tenant',
        'ticket_id filename media_type size_bytes checksum_sha256 created_at', {}),
}


def dataset_rows(name, tenant):
    model, owner, fields, references = DATASETS[name]
    rows = apps.get_model(model).objects.filter(**{owner: tenant})
    if name == 'support_attachments':
        rows = rows.filter(internal=False, purged_at__isnull=True)
    return rows, fields.split(), references


def scoped_prefix(*parts):
    schema = current_schema()
    return (*(() if schema == 'public' else ('resellers', schema)), *map(str, parts))


FILES = {
    'hr_employee_documents': ('file', lambda row: (str(row.tenant_id), str(row.employee_id)), 'checksum_sha256', 'size_bytes'),
    'hr_reimbursement_receipts': ('file', lambda row: (str(row.tenant_id), 'reimbursements', str(row.claim_id)), 'checksum_sha256', 'size_bytes'),
    'hr_tax_declarations': ('proof_file', lambda row: (str(row.tenant_id), 'tax-declarations', str(row.employee_id), str(row.pk)),
        'proof_checksum_sha256', 'proof_size_bytes'),
    'settlement_imports': ('original_file', lambda row: ('settlements', str(row.account_id), str(row.pk)), 'content_hash', None),
    'bank_statements': ('original_file', None, 'content_hash', None),
    'supplier_statements': ('original_file', None, 'content_hash', None),
    'contract_documents': ('private_file', lambda row: scoped_prefix(row.contract.tenant_id, row.contract_id), 'checksum_sha256', 'size_bytes'),
    'support_attachments': ('private_file', lambda row: scoped_prefix(row.ticket.tenant_id, row.ticket_id), 'checksum_sha256', 'size_bytes'),
    'product_offline_receipts': ('file', lambda row: scoped_prefix(row.tenant_id, row.product), 'checksum_sha256', 'size_bytes'),
    'health_claim_documents': ('file', lambda row: scoped_prefix(row.claim.policy.branch.tenant_id, row.claim_id), 'checksum_sha256', 'size_bytes'),
    'health_cashless_documents': ('file', lambda row: scoped_prefix(row.branch.tenant_id, 'cashless', row.case_id), 'checksum_sha256', 'size_bytes'),
    'health_clinical_documents': ('file', lambda row: scoped_prefix(row.branch.tenant_id, row.patient_id), 'checksum_sha256', 'size_bytes'),
}

RECORD_FILENAMES = {'contract_documents', 'product_offline_receipts', 'health_claim_documents',
                    'health_cashless_documents', 'health_clinical_documents'}
OPTIONAL_FILES = {'hr_tax_declarations', 'contract_documents', 'bank_statements', 'supplier_statements'}
UNVERIFIED_FILE_FIELDS = (
    'config.DataSubjectRequestRecord.export_file',
    'config.WhiteLabelConfig.favicon', 'config.WhiteLabelConfig.login_background',
    'config.WhiteLabelConfig.logo_dark', 'config.WhiteLabelConfig.logo_light',
    'contracts.ContractDocument.document', 'contracts.ContractObligation.evidence_attachment',
    'contracts.ContractVersion.document', 'fleet_vehicles.IncidentAttachment.file',
)


def verify_file_path(name, row, field, file, prefix, tenant):
    parts = PurePosixPath(file.name).parts
    if not parts or any(part in {'..', '.', '/'} for part in parts) or '\\' in file.name:
        raise ValidationError(f'A file path could not be verified in {name}.')
    if prefix:
        valid = parts[:-1] == prefix(row)
    else:
        # Older statements have a dated path in the private financial store.
        # Require an exclusive tenant reference as well as their recorded checksum.
        namespace = name.replace('_', '-')
        valid = (len(parts) == 4 and parts[0] == namespace and re.fullmatch(r'\d{4}', parts[1])
                 and re.fullmatch(r'0[1-9]|1[0-2]', parts[2]) and not type(row).objects.filter(
                     **{field: file.name}).exclude(tenant=tenant).exists())
    if not valid or (name in RECORD_FILENAMES and parts[-1].split('.')[0] != str(row.pk)):
        raise ValidationError(f'A file path could not be verified in {name}.')


def export_erp_files(tenant, datasets, budget):
    contents = {}
    for name, (field, prefix, checksum_field, size_field) in FILES.items():
        rows, _, _ = dataset_rows(name, tenant)
        for row in rows.filter(pk__in=[item['id'] for item in datasets[name]]).iterator(chunk_size=100):
            file = getattr(row, field)
            if not file:
                if name in OPTIONAL_FILES:
                    continue
                raise ValidationError(f'A registered file is missing in {name}.')
            verify_file_path(name, row, field, file, prefix, tenant)
            checksum = getattr(row, checksum_field)
            expected_size = getattr(row, size_field) if size_field else None
            if expected_size is not None and expected_size > budget:
                raise ValidationError('Exported file contents exceed the 8 MiB snapshot limit.')
            try:
                with file.open('rb') as source:
                    content = source.read(budget + 1)
            except (OSError, ValueError) as error:
                raise ValidationError(f'A registered file could not be read in {name}.') from error
            if len(content) > budget:
                raise ValidationError('Exported file contents exceed the 8 MiB snapshot limit.')
            if (expected_size is not None and len(content) != expected_size) or sha256(content).hexdigest() != checksum:
                raise ValidationError(f'A file failed size or checksum verification in {name}.')
            budget -= len(content)
            contents[f'{name}:{row.pk}'] = {'sha256': checksum, 'size_bytes': len(content), 'content_base64': b64encode(content).decode('ascii')}
    return contents
