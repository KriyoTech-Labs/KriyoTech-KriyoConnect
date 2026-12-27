from django.urls import path

from . import views
from .reporting import Reports, ScheduleCollection, ScheduleDetail
from .claim_views import (ClaimAccounts, ClaimDetail, Claims, ClaimsAging, ClaimSettlementDetail,
                          ClaimSettlements, Policies, Providers, VerifyPolicy)
from .asset_views import AssetAlerts, AssetDetail, AssetOverview, AssetWorkOrderDetail, Assets, WorkOrders, AssetAMC
from .automation import Automation, AutomationDetail, AutomationReviewers, ReviewTaskDetail, ReviewTasks
from contracts.api import Contracts, ContractDetail, Amendments, AmendmentDetail, TariffMappings
from contracts.document_api import ContractDocuments, ContractDocumentDownload
from .extension_api import Payables, PayableDecision, AssetActivities, AssetParts, MaintenanceInvoice, Budgets
from .integration_api import Connections, ConnectionAction, SyncJobs
from .administration_api import AdministrativeRecords, ClinicalGrants
from .intelligence_api import Intelligence, Telemetry
from .readiness_api import ModuleSettings, Readiness
from .claim_document_api import ClaimDocuments, ClaimDocumentDownload
from .labels import AssetLabel, LabDocument

urlpatterns = [
    path("modules", ModuleSettings.as_view()),
    path("readiness", Readiness.as_view()),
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
    path("administration/grants/<int:pk>", ClinicalGrants.as_view()),
    path("administration/lab-orders/<uuid:pk>/report", LabDocument.as_view()),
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

