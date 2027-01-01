from django.urls import path
from .discharge_api import DischargePlans, DischargeWork, DischargeOptions, DischargeDocument, PatientDischarge
from .cashless_api import CashlessCases, CashlessDetail, CashlessRequests, CashlessRequestAction, CashlessFollowupAction
from .cashless_documents import CashlessDocuments, CashlessDocumentDownload
from .cashless_support import CashlessOptions, CashlessReports

from . import views
from .reporting import Reports, ScheduleCollection, ScheduleDetail
from .claim_views import (ClaimAccounts, ClaimDetail, Claims, ClaimsAging, ClaimSettlementDetail,
                          ClaimSettlements, Policies, Providers, VerifyPolicy)
from .asset_views import AssetAlerts, AssetDetail, AssetOverview, AssetWorkOrderDetail, Assets, WorkOrders, AssetAMC
from .automation import Automation, AutomationDetail, AutomationReviewers, ReviewTaskDetail, ReviewTasks, AutomationHistory
from contracts.api import Contracts, ContractDetail, Amendments, AmendmentDetail, TariffMappings
from contracts.document_api import ContractDocuments, ContractDocumentDownload
from .extension_api import Payables, PayableDecision, AssetActivities, AssetParts, MaintenanceInvoice, Budgets
from .integration_api import Connections, ConnectionAction, SyncJobs
from .administration_api import AdministrativeRecords, ClinicalGrants, ReferenceOptions
from .intelligence_api import Intelligence, Telemetry
from .readiness_api import ModuleSettings, Readiness
from .claim_document_api import ClaimDocuments, ClaimDocumentDownload
from .labels import AssetLabel, LabDocument, PrivacyExport
from .portal_api import PatientPortal, PortalAvailability
from .billing_api import PatientBilling
from .hospital_api import HospitalOverview, HospitalDocument, HospitalEmergencyQueue
from .clinical_documents import ClinicalDocuments, ClinicalDocumentDownload
from .frontdesk_api import (PatientCredentials, PatientSession, FrontDeskPortal, FrontDeskAvailability,
    StaffPatientAccess, CheckInPass, StaffCheckIn, PatientCommunications, StaffMessages, PatientDownload)
from .frontdesk_payments import PatientPayments, PatientPaymentVerify, PatientPaymentWebhook, StaffPaymentReconciliation, StaffPaymentConfiguration
from .flow_api import FlowQueues, FlowQueueAction, FlowTickets, FlowTicketAction, FlowHistory, FlowArrivals, PatientFlowStatus, FlowDisplay, FlowReports

urlpatterns = [
    path("discharge/plans", DischargePlans.as_view()),
    path("discharge/options", DischargeOptions.as_view()),
    path("discharge/plans/<uuid:pk>", DischargePlans.as_view()),
    path("discharge/plans/<uuid:pk>/document", DischargeDocument.as_view()),
    path("discharge/plans/<uuid:pk>/<slug:kind>", DischargeWork.as_view()),
    path("discharge/plans/<uuid:pk>/<slug:kind>/<uuid:item_id>", DischargeWork.as_view()),
    path("frontdesk/discharge", PatientDischarge.as_view()),
    path("frontdesk/discharge/<uuid:pk>", PatientDischarge.as_view()),
    path("cashless/cases", CashlessCases.as_view()),
    path("cashless/options", CashlessOptions.as_view()),
    path("cashless/reports", CashlessReports.as_view()),
    path("cashless/cases/<uuid:pk>", CashlessDetail.as_view()),
    path("cashless/cases/<uuid:pk>/requests", CashlessRequests.as_view()),
    path("cashless/cases/<uuid:pk>/requests/<uuid:request_id>", CashlessRequestAction.as_view()),
    path("cashless/cases/<uuid:pk>/followups/<uuid:followup_id>", CashlessFollowupAction.as_view()),
    path("cashless/cases/<uuid:pk>/documents", CashlessDocuments.as_view()),
    path("cashless/cases/<uuid:pk>/documents/<uuid:document_id>/download", CashlessDocumentDownload.as_view()),
    path("flow/queues", FlowQueues.as_view()),
    path("flow/queues/<uuid:pk>", FlowQueueAction.as_view()),
    path("flow/tickets", FlowTickets.as_view()),
    path("flow/arrivals", FlowArrivals.as_view()),
    path("flow/tickets/<uuid:pk>", FlowTicketAction.as_view()),
    path("flow/tickets/<uuid:pk>/history", FlowHistory.as_view()),
    path("flow/reports", FlowReports.as_view()),
    path("flow/display", FlowDisplay.as_view()),
    path("frontdesk/flow", PatientFlowStatus.as_view()),
    path("frontdesk/auth", PatientCredentials.as_view()),
    path("frontdesk/session", PatientSession.as_view()),
    path("frontdesk/portal", FrontDeskPortal.as_view()),
    path("frontdesk/availability", FrontDeskAvailability.as_view()),
    path("frontdesk/check-in", CheckInPass.as_view()),
    path("frontdesk/communications", PatientCommunications.as_view()),
    path("frontdesk/documents/<slug:kind>/<uuid:pk>", PatientDownload.as_view()),
    path("frontdesk/payments", PatientPayments.as_view()),
    path("frontdesk/payments/webhook", PatientPaymentWebhook.as_view()),
    path("frontdesk/payments/<uuid:pk>/verify", PatientPaymentVerify.as_view()),
    path("frontdesk-staff/access", StaffPatientAccess.as_view()),
    path("frontdesk-staff/check-in", StaffCheckIn.as_view()),
    path("frontdesk-staff/messages", StaffMessages.as_view()),
    path("frontdesk-staff/payments", StaffPaymentReconciliation.as_view()),
    path("frontdesk-staff/payment-configuration", StaffPaymentConfiguration.as_view()),
    path("hospital/emergency", HospitalEmergencyQueue.as_view()),
    path("hospital/documents", ClinicalDocuments.as_view()),
    path("hospital/documents/<uuid:pk>", ClinicalDocuments.as_view()),
    path("hospital/documents/<uuid:pk>/download", ClinicalDocumentDownload.as_view()),
    path("hospital/overview", HospitalOverview.as_view()),
    path("hospital/<slug:resource>/<uuid:pk>/document", HospitalDocument.as_view()),
    path("modules", ModuleSettings.as_view()),
    path("readiness", Readiness.as_view()),
    path("portal", PatientPortal.as_view()),
    path("portal/availability", PortalAvailability.as_view()),
    path("payables", Payables.as_view()),
    path("payables/<uuid:pk>", Payables.as_view()),
    path("payables/instructions/<uuid:pk>", PayableDecision.as_view()),
    path("budgets", Budgets.as_view()),
    path("budgets/<uuid:pk>", Budgets.as_view()),
    path("assets/activity", AssetActivities.as_view()),
    path("assets/activity/<uuid:pk>", AssetActivities.as_view()),
    path("assets/parts", AssetParts.as_view()),
    path("assets/work-orders/<uuid:pk>/invoice", MaintenanceInvoice.as_view()),
    path("assets/<uuid:pk>/label", AssetLabel.as_view()),
    path("integrations", Connections.as_view()),
    path("integrations/<uuid:pk>", ConnectionAction.as_view()),
    path("integrations/jobs", SyncJobs.as_view()),
    path("integrations/jobs/<uuid:pk>", SyncJobs.as_view()),
    path("administration/grants", ClinicalGrants.as_view()),
    path("administration/reference-options", ReferenceOptions.as_view()),
    path("administration/grants/<int:pk>", ClinicalGrants.as_view()),
    path("administration/billing-evidence", PatientBilling.as_view()),
    path("administration/billing-evidence/<uuid:pk>", PatientBilling.as_view()),
    path("administration/lab-orders/<uuid:pk>/report", LabDocument.as_view()),
    path("administration/privacy-requests/<uuid:pk>/export", PrivacyExport.as_view()),
    path("administration/<slug:resource>", AdministrativeRecords.as_view()),
    path("administration/<slug:resource>/<uuid:pk>", AdministrativeRecords.as_view()),
    path("intelligence", Intelligence.as_view()),
    path("telemetry", Telemetry.as_view()),
    path("insurance/claims/<uuid:pk>/documents", ClaimDocuments.as_view()),
    path("insurance/claims/<uuid:pk>/documents/<uuid:document_id>/download", ClaimDocumentDownload.as_view()),
    path("contracts", Contracts.as_view()),
    path("contracts/<uuid:pk>", ContractDetail.as_view()),
    path("contracts/<uuid:pk>/amendments", Amendments.as_view()),
    path("contracts/<uuid:pk>/amendments/<int:amendment_id>", AmendmentDetail.as_view()),
    path("contracts/<uuid:pk>/tariff-mappings", TariffMappings.as_view()),
    path("contracts/<uuid:pk>/documents", ContractDocuments.as_view()),
    path("contracts/<uuid:pk>/documents/<uuid:document_id>/download", ContractDocumentDownload.as_view()),
    path("automation", Automation.as_view()),
    path("automation/<int:pk>", AutomationDetail.as_view()),
    path("automation/reviewers", AutomationReviewers.as_view()),
    path("automation/history", AutomationHistory.as_view()),
    path("automation/tasks", ReviewTasks.as_view()),
    path("automation/tasks/<int:pk>", ReviewTaskDetail.as_view()),
    path("options", views.Options.as_view()),
    path("overview", views.Dashboard.as_view()),
    path("import", views.Import.as_view()),
    path("rules", views.Rules.as_view()),
    path("exceptions", views.Exceptions.as_view()),
    path("exceptions/<uuid:pk>", views.ExceptionDetail.as_view()),
    path("procurement", views.Procurement.as_view()),
    path("procurement/<uuid:pk>", views.Procurement.as_view()),
    path("inventory", views.Inventory.as_view()),
    path("inventory/options", views.InventoryOptions.as_view()),
    path("department-access", views.DepartmentAccess.as_view()),
    path("department-access/<uuid:pk>", views.DepartmentAccessDetail.as_view()),
    path("reports", Reports.as_view()),
    path("report-schedules", ScheduleCollection.as_view()),
    path("report-schedules/<int:pk>", ScheduleDetail.as_view()),
    path("insurance/providers", Providers.as_view()),
    path("insurance/policies", Policies.as_view()),
    path("insurance/policies/<uuid:pk>/verify", VerifyPolicy.as_view()),
    path("insurance/claims", Claims.as_view()),
    path("insurance/claims/<uuid:pk>", ClaimDetail.as_view()),
    path("insurance/claims/<uuid:pk>/accounts", ClaimAccounts.as_view()),
    path("insurance/claims/<uuid:pk>/settlements", ClaimSettlements.as_view()),
    path("insurance/claims/<uuid:pk>/settlements/<uuid:settlement_id>", ClaimSettlementDetail.as_view()),
    path("insurance/aging", ClaimsAging.as_view()),
    path("assets", Assets.as_view()),
    path("assets/<uuid:pk>", AssetDetail.as_view()),
    path("assets/<uuid:pk>/amc", AssetAMC.as_view()),
    path("assets/work-orders", WorkOrders.as_view()),
    path("assets/work-orders/<uuid:pk>", AssetWorkOrderDetail.as_view()),
    path("assets/overview", AssetOverview.as_view()),
    path("assets/alerts", AssetAlerts.as_view()),
]

