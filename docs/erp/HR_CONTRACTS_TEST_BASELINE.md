# Backend test baseline comparison

Both runs use disposable local PostgreSQL databases with schema synchronization (`--nomigrations`), test queues/email, temporary media storage and external provider connections blocked. These runs do not establish frontend/browser or production acceptance.

| Outcome | Before | After |
|---|---:|---:|
| passed | 750 | 887 |
| failed | 146 | 55 |
| error | 0 | 0 |
| skipped | 1 | 1 |

Collected before: 897; after: 943.
Previously passing cases now failing/error: **0**.
Previously failing/error cases now passing: **91**.
Added cases: 46; removed cases: 0.

Outcome comparison only. Existing failed tests can still hide additional defects; failure causes are not proven identical.

## Remaining failures by module

| Module | Failed | Setup/teardown errors |
|---|---:|---:|
| admin_console | 11 | 0 |
| commercial | 1 | 0 |
| communications | 4 | 0 |
| fleet | 18 | 0 |
| healthcare | 3 | 0 |
| invoices | 3 | 0 |
| matching | 2 | 0 |
| partners | 1 | 0 |
| phase3 | 7 | 0 |
| reconciliation | 5 | 0 |

## Regressions from passing cases

None.

## Resolved cases

- `admin_console/test_kriyohr_product.py::test_announcements_are_workspace_private_and_hr_published`
- `admin_console/test_kriyohr_product.py::test_attendance_correction_requires_manager_review_and_audits_without_reason`
- `admin_console/test_kriyohr_product.py::test_attendance_self_service_is_tenant_scoped_and_audited`
- `admin_console/test_kriyohr_product.py::test_certifications_are_workspace_private_and_verification_does_not_reveal_employee_identity`
- `admin_console/test_kriyohr_product.py::test_comp_off_requests_are_tenant_scoped_audited_and_do_not_change_leave_balances`
- `admin_console/test_kriyohr_product.py::test_employee_documents_are_private_tenant_scoped_and_self_service`
- `admin_console/test_kriyohr_product.py::test_employee_leave_is_tenant_scoped_audited_and_manager_approved`
- `admin_console/test_kriyohr_product.py::test_gate_passes_are_self_scoped_and_hr_decisions_are_audited`
- `admin_console/test_kriyohr_product.py::test_goals_and_kpis_are_tenant_scoped_and_score_uses_active_weighted_kpis`
- `admin_console/test_kriyohr_product.py::test_grievances_are_reporter_private_and_investigation_notes_are_hr_only`
- `admin_console/test_kriyohr_product.py::test_helpdesk_tickets_are_private_to_employee_and_managed_by_hr`
- `admin_console/test_kriyohr_product.py::test_holiday_calendar_is_workspace_scoped_and_hr_managed`
- `admin_console/test_kriyohr_product.py::test_hr_api_requires_hr_entitlement_then_enforces_role_and_tenant`
- `admin_console/test_kriyohr_product.py::test_hr_assets_are_tenant_scoped_and_assignments_are_private_and_audited`
- `admin_console/test_kriyohr_product.py::test_hr_dashboard_returns_only_tenant_aggregate_counts`
- `admin_console/test_kriyohr_product.py::test_hr_entitlement_and_payment_do_not_change_connect_subscription`
- `admin_console/test_kriyohr_product.py::test_hr_form_templates_are_tenant_scoped_and_only_hr_can_create`
- `admin_console/test_kriyohr_product.py::test_hr_loan_applications_are_private_and_approval_does_not_disburse_or_change_payroll`
- `admin_console/test_kriyohr_product.py::test_hr_salary_revisions_are_self_scoped_and_isolated_from_driver_payroll`
- `admin_console/test_kriyohr_product.py::test_hr_shifts_and_assignments_are_workspace_scoped_and_role_checked`
- `admin_console/test_kriyohr_product.py::test_job_offers_are_workspace_scoped_audited_and_isolated_from_employee_payroll`
- `admin_console/test_kriyohr_product.py::test_kriyohr_checkout_uses_selected_source_plan_and_snapshots_it`
- `admin_console/test_kriyohr_product.py::test_kriyohr_source_tiers_are_super_admin_configurable`
- `admin_console/test_kriyohr_product.py::test_offboarding_clearance_and_access_are_scoped`
- `admin_console/test_kriyohr_product.py::test_onboarding_plan_is_tenant_scoped_and_cannot_complete_open_tasks`
- `admin_console/test_kriyohr_product.py::test_overtime_request_checks_attendance_owner_and_manager_approval`
- `admin_console/test_kriyohr_product.py::test_payroll_draft_snapshots_full_month_amounts_and_employee_self_access`
- `admin_console/test_kriyohr_product.py::test_performance_reviews_are_sensitive_tenant_scoped_and_hr_managed`
- `admin_console/test_kriyohr_product.py::test_recruitment_workflow_is_private_and_tenant_scoped`
- `admin_console/test_kriyohr_product.py::test_reimbursement_claims_are_private_approved_without_payment_and_audited`
- `admin_console/test_kriyohr_product.py::test_reimbursement_receipts_are_scanned_private_and_visible_only_to_claimant_manager_and_hr`
- `admin_console/test_kriyohr_product.py::test_resume_text_parser_is_workspace_gated_transient_and_audited_without_content`
- `admin_console/test_kriyohr_product.py::test_salary_components_are_workspace_scoped_and_self_visible`
- `admin_console/test_kriyohr_product.py::test_surveys_are_single_submission_and_results_are_aggregate_only`
- `admin_console/test_kriyohr_product.py::test_tax_declarations_are_private_reviewed_and_proof_upload_fails_closed`
- `admin_console/test_kriyohr_product.py::test_timesheet_draft_submission_and_manager_approval_are_workspace_scoped`
- `admin_console/test_kriyohr_product.py::test_training_courses_and_enrollments_are_tenant_scoped_and_role_checked`
- `tests/unit/contracts/test_models.py::ContractClauseModelTests::test_clause_category_choices`
- `tests/unit/contracts/test_models.py::ContractClauseModelTests::test_clause_creation`
- `tests/unit/contracts/test_models.py::ContractDocumentModelTests::test_document_creation`
- `tests/unit/contracts/test_models.py::ContractDocumentModelTests::test_document_version_unique_together`
- `tests/unit/contracts/test_models.py::ContractModelTests::test_contract_creation`
- `tests/unit/contracts/test_models.py::ContractModelTests::test_contract_status_choices`
- `tests/unit/contracts/test_models.py::ContractModelTests::test_contract_type_relationship`
- `tests/unit/contracts/test_models.py::ContractModelTests::test_contract_with_all_fields`
- `tests/unit/contracts/test_models.py::ContractObligationModelTests::test_obligation_creation_one_time`
- `tests/unit/contracts/test_models.py::ContractObligationModelTests::test_obligation_creation_recurring`
- `tests/unit/contracts/test_models.py::ContractObligationModelTests::test_obligation_due_date_proximity`
- `tests/unit/contracts/test_models.py::ContractObligationModelTests::test_obligation_frequency_choices`
- `tests/unit/contracts/test_models.py::ContractRenewalModelTests::test_renewal_creation`
- `tests/unit/contracts/test_models.py::ContractRenewalModelTests::test_renewal_status_workflow`
- `tests/unit/contracts/test_models.py::ContractRiskModelTests::test_risk_creation`
- `tests/unit/contracts/test_models.py::ContractRiskModelTests::test_risk_review_status_transition`
- `tests/unit/contracts/test_models.py::ContractRiskModelTests::test_risk_severity_choices`
- `tests/unit/contracts/test_models.py::ContractSLAModelTests::test_sla_creation`
- `tests/unit/contracts/test_models.py::ContractSLAModelTests::test_sla_metrics_choices`
- `tests/unit/contracts/test_models.py::ContractSLAModelTests::test_sla_primary_flag`
- `tests/unit/contracts/test_models.py::ContractStatusModelTests::test_status_is_text_choices`
- `tests/unit/contracts/test_models.py::ContractTypeModelTests::test_contract_type_creation`
- `tests/unit/contracts/test_models.py::ContractTypeModelTests::test_contract_type_unique_code`
- `tests/unit/contracts/test_views.py::ContractFinancialIntegrationTests::test_duplicate_risk_detection`
- `tests/unit/contracts/test_views.py::ContractFinancialIntegrationTests::test_financial_metrics_computation`
- `tests/unit/contracts/test_views.py::ContractModelRelationshipTests::test_contract_has_many_clauses`
- `tests/unit/contracts/test_views.py::ContractModelRelationshipTests::test_contract_has_many_documents`
- `tests/unit/contracts/test_views.py::ContractModelRelationshipTests::test_contract_has_many_obligations`
- `tests/unit/contracts/test_views.py::ContractModelRelationshipTests::test_contract_has_many_renewals`
- `tests/unit/contracts/test_views.py::ContractModelRelationshipTests::test_contract_has_many_risks`
- `tests/unit/contracts/test_views.py::ContractModelRelationshipTests::test_contract_has_many_slas`
- `tests/unit/contracts/test_views.py::ContractSerializerTests::test_contract_list_serializer`
- `tests/unit/contracts/test_views.py::ContractSerializerTests::test_contract_serializer_invalid_data`
- `tests/unit/contracts/test_views.py::ContractSerializerTests::test_contract_serializer_valid_data`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_assistant_query_empty`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_assistant_query_endpoint`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_contract_comparison_endpoint`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_create_contract`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_create_contract_missing_required`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_delete_contract`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_financial_metrics_endpoint`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_invoice_integration_endpoint`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_list_contracts`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_list_contracts_with_counterparty_filter`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_list_contracts_with_search_query`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_list_contracts_with_status_filter`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_partial_update_contract`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_payment_schedule_endpoint`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_retrieve_contract`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_retrieve_contract_404`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_risk_summary_endpoint`
- `tests/unit/contracts/test_views.py::ContractViewAPITests::test_update_contract`
- `tests/unit/contracts/test_workflow.py::FullContractLifecycleTest::test_complete_contract_lifecycle_with_analysis`
- `tests/unit/contracts/test_workflow.py::FullContractLifecycleTest::test_contract_lifecycle_minimal`

## New cases

- `admin_console/test_kriyohr_product.py::test_self_service_requires_active_assignment_and_retains_tenant_scope[assets-HR_SELF_SERVICE]`
- `admin_console/test_kriyohr_product.py::test_self_service_requires_active_assignment_and_retains_tenant_scope[forms-HR_SELF_SERVICE]`
- `admin_console/test_kriyohr_product.py::test_self_service_requires_active_assignment_and_retains_tenant_scope[loans-VIEW_LEAVE]`
- `admin_console/test_kriyohr_product.py::test_self_service_requires_active_assignment_and_retains_tenant_scope[onboarding-HR_SELF_SERVICE]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-bad_assignment]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-bad_method]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-empty_receipt]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-fake_type]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-future]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-missing_receipt]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-negative]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-overpayment]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-oversized]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-short_reason]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[healthcare-unknown_field]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-bad_assignment]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-bad_method]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-empty_receipt]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-fake_type]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-future]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-missing_receipt]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-negative]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-overpayment]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-oversized]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-short_reason]`
- `admin_console/test_offline_product_payments.py::test_invalid_receipts_and_payments_do_not_record_money[kriyocrm-unknown_field]`
- `admin_console/test_offline_product_payments.py::test_offline_recording_requires_super_admin[healthcare-ADMIN]`
- `admin_console/test_offline_product_payments.py::test_offline_recording_requires_super_admin[healthcare-BILLING_ADMIN]`
- `admin_console/test_offline_product_payments.py::test_offline_recording_requires_super_admin[healthcare-READ_ONLY]`
- `admin_console/test_offline_product_payments.py::test_offline_recording_requires_super_admin[healthcare-SUPPORT]`
- `admin_console/test_offline_product_payments.py::test_offline_recording_requires_super_admin[kriyocrm-ADMIN]`
- `admin_console/test_offline_product_payments.py::test_offline_recording_requires_super_admin[kriyocrm-BILLING_ADMIN]`
- `admin_console/test_offline_product_payments.py::test_offline_recording_requires_super_admin[kriyocrm-READ_ONLY]`
- `admin_console/test_offline_product_payments.py::test_offline_recording_requires_super_admin[kriyocrm-SUPPORT]`
- `admin_console/test_offline_product_payments.py::test_partial_and_full_recording_receipts_and_retry_do_not_extend_access[healthcare]`
- `admin_console/test_offline_product_payments.py::test_partial_and_full_recording_receipts_and_retry_do_not_extend_access[kriyocrm]`
- `admin_console/test_offline_product_payments.py::test_reassignment_requires_fresh_payment_context[healthcare]`
- `admin_console/test_offline_product_payments.py::test_reassignment_requires_fresh_payment_context[kriyocrm]`
- `admin_console/test_offline_product_payments.py::test_receipts_are_isolated_by_product_tenant_and_billing_role[healthcare]`
- `admin_console/test_offline_product_payments.py::test_receipts_are_isolated_by_product_tenant_and_billing_role[kriyocrm]`
- `admin_console/test_offline_product_payments.py::test_rollback_removes_uploaded_file_and_payment[healthcare]`
- `admin_console/test_offline_product_payments.py::test_rollback_removes_uploaded_file_and_payment[kriyocrm]`
- `admin_console/test_offline_product_payments.py::test_scan_failure_fails_closed[healthcare-failure0-503]`
- `admin_console/test_offline_product_payments.py::test_scan_failure_fails_closed[healthcare-failure1-400]`
- `admin_console/test_offline_product_payments.py::test_scan_failure_fails_closed[kriyocrm-failure0-503]`
- `admin_console/test_offline_product_payments.py::test_scan_failure_fails_closed[kriyocrm-failure1-400]`

## Removed cases

None.

Individual node outcomes are retained in PRIORITY_BASELINE_AFTER.json and HR_CONTRACTS_BASELINE_AFTER.json. Existing failure/skip outcomes are retained; see added/removed cases above. Opt-in browser acceptance is separate.
