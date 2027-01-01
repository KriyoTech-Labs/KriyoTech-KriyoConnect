export const adminTools = [
  ["organizations", "Company lifecycle", "organizations.read", "Workspace"],
  [
    "structure",
    "Legal companies and branches",
    "organizations.read",
    "Workspace",
  ],
  ["users", "Global users", "users.read", "Governance"],
  ["applications", "Application registry", "applications.read", "Workspace"],
  ["plans", "Subscription plan catalog", "billing.read", "Billing & revenue"],
  ["contracts", "Plan versions", "billing.read", "Billing & revenue"],
  ["billing", "Billing invoices", "billing.read", "Billing & revenue"],
  ["reports", "Revenue analytics", "billing.read", "Billing & revenue"],
  ["usage", "Resource budgets", "usage.read", "Operations"],
  ["integrations", "Integration controls", "integrations.read", "Operations"],
  ["automation", "Scheduled automation", "automation.read", "Operations"],
  ["ai-agents", "AI governance", "automation.read", "Operations"],
  ["ai-executions", "AI usage", "automation.read", "Operations"],
  [
    "infrastructure",
    "Infrastructure incidents",
    "infrastructure.read",
    "Operations",
  ],
  ["database", "Database and backups", "database.read", "Operations"],
  ["exports", "Data export and recovery", "data.export", "Operations"],
  ["tickets", "Customer support", "support.read", "Customer support"],
  [
    "support-analytics",
    "Support analytics",
    "support.read",
    "Customer support",
  ],
  ["knowledge", "Knowledge base", "support.read", "Customer support"],
  ["support", "Approved support access", "support.request", "Customer support"],
  ["announcements", "Announcements", "notifications.read", "Operations"],
  [
    "notification-templates",
    "Lifecycle templates",
    "notifications.read",
    "Operations",
  ],
  ["settings", "Platform settings", "settings.read", "Governance"],
  ["security", "Security incidents", "security.read", "Governance"],
  ["privacy", "Privacy requests", "privacy.read", "Governance"],
  ["access", "Staff capabilities", "access.manage", "Governance"],
  ["audit", "Platform audit history", "audit.read", "Governance"],
] as const;

export const adminToolHref = (section: string) =>
  `/admin-console/tools/${section}`;

export function canonicalAdminPath(requested: string) {
  const queryAt = requested.indexOf("?");
  const path = queryAt < 0 ? requested : requested.slice(0, queryAt);
  const query = queryAt < 0 ? "" : requested.slice(queryAt);
  if (path === "/super-admin" || path === "/super-admin/")
    return `/admin-console${query}`;
  if (path.startsWith("/super-admin/")) {
    const section = path.slice("/super-admin/".length).replace(/\/$/, "");
    if (
      section === "organization" ||
      adminTools.some(([key]) => key === section)
    )
      return `${adminToolHref(section)}${query}`;
    return "/admin-console";
  }
  return requested;
}
