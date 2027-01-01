import { PlatformSettings } from "@/components/admin/platform-settings";
import { PlatformPrivacy } from "@/components/admin/platform-privacy";
import { PlatformNotificationTemplates } from "@/components/admin/platform-notification-templates";
import { PlatformUsage } from "@/components/admin/platform-usage";
import { PlatformIntegrationHub } from "@/components/admin/platform-integration-hub";
import { PlatformOrganization } from "@/components/admin/platform-organization";
import {
  PlatformKnowledge,
  PlatformSupportAnalytics,
} from "@/components/admin/platform-knowledge";
import {
  PlatformDatabase,
  PlatformExports,
} from "@/components/admin/platform-data";
import { PlatformRevenue } from "@/components/admin/platform-revenue";
import { notFound } from "next/navigation";
import { PlatformWorkspace } from "@/components/admin/platform-workspace";
import { PlatformApplications } from "@/components/admin/platform-applications";
import { PlatformContracts } from "@/components/admin/platform-contracts";
import { PlatformStructure } from "@/components/admin/platform-structure";
import { PlatformTickets } from "@/components/admin/platform-tickets";

const sections = [
  "organizations",
  "applications",
  "access",
  "support",
  "audit",
  "plans",
  "billing",
  "infrastructure",
  "security",
  "users",
  "usage",
  "integrations",
  "automation",
  "ai-agents",
  "ai-executions",
  "announcements",
] as const;
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ section: string }>;
  searchParams: Promise<{ organization?: string; q?: string }>;
}) {
  const { section } = await params;
  if (section === "notification-templates")
    return <PlatformNotificationTemplates />;
  if (section === "privacy")
    return (
      <PlatformPrivacy organization={(await searchParams).organization || ""} />
    );
  if (section === "usage")
    return (
      <PlatformUsage organization={(await searchParams).organization || ""} />
    );
  if (section === "integrations")
    return (
      <PlatformIntegrationHub
        organization={(await searchParams).organization || ""}
      />
    );
  if (section === "organization")
    return (
      <PlatformOrganization
        organization={(await searchParams).organization || ""}
      />
    );
  if (section === "knowledge") return <PlatformKnowledge />;
  if (section === "support-analytics") return <PlatformSupportAnalytics />;
  if (section === "database") return <PlatformDatabase />;
  if (section === "exports") return <PlatformExports />;
  if (section === "reports") return <PlatformRevenue />;
  if (section === "settings") return <PlatformSettings />;
  if (section === "contracts") return <PlatformContracts />;
  if (section === "structure")
    return (
      <PlatformStructure
        organization={(await searchParams).organization || ""}
      />
    );
  if (section === "tickets")
    return <PlatformTickets initialQuery={(await searchParams).q || ""} />;
  const resource = sections.find((value) => value === section);
  if (!resource) notFound();
  if (resource === "applications")
    return (
      <PlatformApplications
        key={(await searchParams).q || ""}
        initialQuery={(await searchParams).q || ""}
        organization={(await searchParams).organization || ""}
      />
    );
  return (
    <PlatformWorkspace
      key={`${resource}:${(await searchParams).q || ""}`}
      initialQuery={(await searchParams).q || ""}
      resource={resource}
    />
  );
}
