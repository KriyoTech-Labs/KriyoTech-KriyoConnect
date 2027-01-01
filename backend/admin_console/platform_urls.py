from django.urls import path
from . import platform_views as views
from .application_api import ApplicationDetail, TenantApplications, ApplicationRollout
from .subscription_api import PlanVersions, BindVersion, Usage
from .organization_structure import LegalCompanies, OrganizationStructure
from .support_center import Tickets, TicketDetail, SupportSLAs, SupportAssignees
from .platform_settings import Settings
from .platform_notifications import Announcements, AnnouncementDeliveries
from .operations_api import Integrations, Automation, AIAgents, AIExecutions
from .platform_reports import Revenue
from .data_management import DatabaseOverview, BackupHistory, MetadataExports, MetadataDownload
from .global_users import GlobalUsers
from .platform_search import Search
from .platform_monitoring import Monitoring
from .support_knowledge import SupportArticles, SupportAnalytics
from .organization_lifecycle import OrganizationLifecycle
from .organization_governance import (OrganizationProfile, OrganizationVerification, OrganizationTrial, OrganizationAdministrators,
    OrganizationInvitation, OrganizationArchive, OrganizationRetention, OrganizationOffboardings)
from .organization_branding import OrganizationBranding, OrganizationBrandAsset, OrganizationDomain
from .subscription_transitions import (SubscriptionTransitions, TransitionCheckout, TransitionVerification, TransitionReconciliation, SubscriptionCancellation)
from .integration_registry import IntegrationProviders, IntegrationCredentialRotation, IntegrationSyncRuns, IntegrationWebhookDeliveries, IntegrationRetry, IntegrationUncertainWrites
from .usage_reservations import UsageReservations, ResourceBudgets
from .privacy_workflows import PrivacyCases, PrivacyCase
from .support_attachments import SupportAttachments
from .lifecycle_notifications import LifecycleTemplates, LifecycleDeliveries
from .books_recovery import AccountingExports, AccountingExportDownload, AccountingSetupRestore, StageAccountingSnapshot
from .tenant_business_recovery import TenantBusinessExports, TenantBusinessRestore
from .journal_recovery import JournalRecovery
from .workflow_record_recovery import WorkflowRecordRecovery
from .tenant_archive import TenantArchiveDownload, TenantArchiveExports, TenantArchiveStatus, TenantArchiveTicket
from .archive_restore import (ArchiveRestoreChunk, ArchiveRestoreProjection, ArchiveRestoreProjectionStatus,
    ArchiveRestoreSource, ArchiveRestoreUpload)

urlpatterns = [
    path('me', views.Identity.as_view()),
    path('privacy-requests', PrivacyCases.as_view()),
    path('privacy-requests/<uuid:case_id>', PrivacyCase.as_view()),
    path('users', GlobalUsers.as_view()),
    path('search', Search.as_view()),
    path('monitoring', Monitoring.as_view()),
    path('overview', views.Overview.as_view()),
    path('organizations', views.Organizations.as_view()),
    path('organizations/<uuid:tenant_id>', views.OrganizationSummary.as_view()),
    path('organizations/<uuid:tenant_id>/lifecycle', OrganizationLifecycle.as_view()),
    path('organizations/<uuid:tenant_id>/profile', OrganizationProfile.as_view()),
    path('organizations/<uuid:tenant_id>/branding', OrganizationBranding.as_view()),
    path('organizations/<uuid:tenant_id>/brand-assets', OrganizationBrandAsset.as_view()),
    path('organizations/<uuid:tenant_id>/domain', OrganizationDomain.as_view()),
    path('organizations/<uuid:tenant_id>/verification', OrganizationVerification.as_view()),
    path('organizations/<uuid:tenant_id>/trial', OrganizationTrial.as_view()),
    path('organizations/<uuid:tenant_id>/administrators', OrganizationAdministrators.as_view()),
    path('organizations/<uuid:tenant_id>/invitations/<uuid:invitation_id>', OrganizationInvitation.as_view()),
    path('organizations/<uuid:tenant_id>/archive', OrganizationArchive.as_view()),
    path('organizations/<uuid:tenant_id>/retention', OrganizationRetention.as_view()),
    path('organizations/<uuid:tenant_id>/offboarding', OrganizationOffboardings.as_view()),
    path('organizations/<uuid:tenant_id>/legal-companies', LegalCompanies.as_view()),
    path('organizations/<uuid:tenant_id>/structure', OrganizationStructure.as_view()),
    path('applications', views.Applications.as_view()),
    path('applications/<slug:key>', ApplicationDetail.as_view()),
    path('applications/<slug:key>/rollout', ApplicationRollout.as_view()),
    path('organizations/<uuid:tenant_id>/applications', TenantApplications.as_view()),
    path('organizations/<uuid:tenant_id>/applications/<slug:key>', TenantApplications.as_view()),
    path('provisioning-plans', views.ProvisioningPlans.as_view()),
    path('plans', views.Plans.as_view()),
    path('plans/<uuid:plan_id>/versions', PlanVersions.as_view()),
    path('organizations/<uuid:tenant_id>/subscription-version', BindVersion.as_view()),
    path('organizations/<uuid:tenant_id>/subscription-transitions', SubscriptionTransitions.as_view()),
    path('organizations/<uuid:tenant_id>/subscription-transitions/<uuid:transition_id>/checkout', TransitionCheckout.as_view()),
    path('organizations/<uuid:tenant_id>/subscription-transitions/<uuid:transition_id>/verify', TransitionVerification.as_view()),
    path('organizations/<uuid:tenant_id>/subscription-transitions/<uuid:transition_id>/reconcile', TransitionReconciliation.as_view()),
    path('organizations/<uuid:tenant_id>/subscription-cancellation', SubscriptionCancellation.as_view()),
    path('usage', Usage.as_view()),
    path('usage-reservations', UsageReservations.as_view()),
    path('organizations/<uuid:tenant_id>/resource-budgets', ResourceBudgets.as_view()),
    path('billing', views.Billing.as_view()),
    path('security', views.Security.as_view()),
    path('infrastructure', views.Infrastructure.as_view()),
    path('access', views.Access.as_view()),
    path('support-sessions', views.SupportSessions.as_view()),
    path('tickets', Tickets.as_view()),
    path('support-analytics', SupportAnalytics.as_view()),
    path('support-articles', SupportArticles.as_view()),
    path('support-articles/<uuid:article_id>', SupportArticles.as_view()),
    path('tickets/<uuid:ticket_id>', TicketDetail.as_view()),
    path('tickets/<uuid:ticket_id>/attachments', SupportAttachments.as_view()),
    path('tickets/<uuid:ticket_id>/attachments/<uuid:attachment_id>', SupportAttachments.as_view()),
    path('support-slas', SupportSLAs.as_view()),
    path('support-assignees', SupportAssignees.as_view()),
    path('settings', Settings.as_view()),
    path('integrations', Integrations.as_view()),
    path('integration-providers', IntegrationProviders.as_view()),
    path('integration-sync-runs', IntegrationSyncRuns.as_view()),
    path('integration-uncertain-writes', IntegrationUncertainWrites.as_view()),
    path('organizations/<uuid:tenant_id>/integration-sync-runs/<uuid:run_id>/retry', IntegrationRetry.as_view()),
    path('integration-webhook-deliveries', IntegrationWebhookDeliveries.as_view()),
    path('organizations/<uuid:tenant_id>/integrations/<uuid:connection_id>/rotate', IntegrationCredentialRotation.as_view()),
    path('automation', Automation.as_view()),
    path('ai-agents', AIAgents.as_view()),
    path('ai-executions', AIExecutions.as_view()),
    path('reports/revenue', Revenue.as_view()),
    path('database', DatabaseOverview.as_view()),
    path('database/backups', BackupHistory.as_view()),
    path('exports', MetadataExports.as_view()),
    path('accounting-exports', AccountingExports.as_view()),
    path('tenant-business-exports', TenantBusinessExports.as_view()),
    path('tenant-business-restore', TenantBusinessRestore.as_view()),
    path('journal-recovery', JournalRecovery.as_view()),
    path('workflow-record-recovery', WorkflowRecordRecovery.as_view()),
    path('tenant-archives', TenantArchiveExports.as_view()),
    path('tenant-archives/<uuid:job_id>', TenantArchiveStatus.as_view()),
    path('tenant-archives/<uuid:job_id>/ticket', TenantArchiveTicket.as_view()),
    path('tenant-archives/<uuid:job_id>/download', TenantArchiveDownload.as_view()),
    path('archive-restore-sources', ArchiveRestoreSource.as_view()),
    path('archive-restore-sources/<uuid:source_id>', ArchiveRestoreUpload.as_view()),
    path('archive-restore-sources/<uuid:source_id>/part', ArchiveRestoreChunk.as_view()),
    path('archive-restore-sources/<uuid:source_id>/selection', ArchiveRestoreProjection.as_view()),
    path('archive-restore-sources/<uuid:source_id>/selection/<uuid:selection_id>', ArchiveRestoreProjectionStatus.as_view()),
    path('accounting-exports/stage', StageAccountingSnapshot.as_view()),
    path('accounting-exports/<uuid:export_id>/download', AccountingExportDownload.as_view()),
    path('accounting-setup-restore', AccountingSetupRestore.as_view()),
    path('exports/<uuid:export_id>/download', MetadataDownload.as_view()),
    path('announcements', Announcements.as_view()),
    path('notification-templates', LifecycleTemplates.as_view()),
    path('notification-deliveries', LifecycleDeliveries.as_view()),
    path('announcements/<uuid:announcement_id>/deliveries', AnnouncementDeliveries.as_view()),
    path('support-sessions/<uuid:session_id>', views.SupportDetail.as_view()),
    path('audit', views.Audit.as_view()),
]
