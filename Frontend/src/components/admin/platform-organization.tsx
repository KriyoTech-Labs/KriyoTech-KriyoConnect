"use client";
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Stack,
  Tab,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
import { PlatformApplications } from "./platform-applications";
import { PlatformStructure } from "./platform-structure";
import { PlatformWorkspace } from "./platform-workspace";
import { PlatformTickets } from "./platform-tickets";
import { PlatformOrganizationLifecycle } from "./platform-organization-lifecycle";
import { PlatformSubscriptionChanges } from "./platform-subscription-changes";
import { PlatformIntegrationHub } from "./platform-integration-hub";
import { PlatformUsage } from "./platform-usage";
type Summary = {
  id: string;
  name: string;
  workspace_key: string;
  users: number;
  branches: number;
  archived?: boolean;
  subscription: {
    id: string;
    status: string;
    plan: string | null;
    trial_ends_at: string | null;
    current_period_end: string | null;
    cancel_at_period_end?: boolean;
  } | null;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformOrganization({
  organization,
}: {
  organization: string;
}) {
  const identity = usePlatformIdentity(),
    allowed = (capability: string) =>
      !!identity?.capabilities.includes(capability);
  const [summary, setSummary] = useState<Summary | null>(null),
    [revision, setRevision] = useState(0),
    [error, setError] = useState(""),
    [tab, setTab] = useState("overview");
  const [action, setAction] = useState(""),
    [reason, setReason] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!organization || !identity?.capabilities.includes("organizations.read")) return;
    const controller = new AbortController();
    setError("");
    apiFetch(`/platform/organizations/${encodeURIComponent(organization)}`, {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setSummary(data);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [organization, revision, identity]);
  async function changeLifecycle() {
    if (!summary?.subscription) return;
    setBusy(true);
    setError("");
    try {
      await read(
        await apiFetch(`/platform/organizations/${organization}/lifecycle`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action,
            subscription_id: summary.subscription.id,
            expected_status: summary.subscription.status,
            confirm: true,
            reason,
          }),
        }),
      );
      setAction("");
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const tabs = [
    ["overview", "Overview", "organizations.read"],
    ["lifecycle", "Onboarding and lifecycle", "organizations.read"],
    ["users", "Users", "users.read"],
    ["applications", "Applications", "applications.read"],
    ["structure", "Legal companies", "organizations.read"],
    ["billing", "Billing", "billing.read"],
    ["subscription", "Subscription", "billing.read"],
    ["usage", "Usage", "usage.read"],
    ["integrations", "Integrations", "integrations.read"],
    ["tickets", "Support", "support.read"],
    ["audit", "Audit", "audit.read"],
  ].filter(([, , capability]) => allowed(capability));
  if (!allowed("organizations.read"))
    return (
      <Alert severity="warning">
        Organization reading permission is required.
      </Alert>
    );
  if (!organization)
    return (
      <Alert severity="warning">
        Choose an organization from the organization directory.
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">{summary?.name || "Organization"}</Typography>
      {error && !action && <Alert severity="error">{error}</Alert>}
      <Tabs
        value={tab}
        onChange={(_, value) => setTab(value)}
        variant="scrollable"
        scrollButtons="auto"
        aria-label="Organization sections"
      >
        {tabs.map(([key, label]) => (
          <Tab key={key} value={key} label={label} />
        ))}
      </Tabs>
      {summary && tab === "overview" && (
        <>
          <Typography>Workspace: {summary.workspace_key}</Typography>
          <Typography>
            {summary.users} active memberships · {summary.branches} active
            branches
          </Typography>
          <Typography>
            Subscription: {summary.subscription?.status || "Unassigned"} ·{" "}
            {summary.subscription?.plan ||
              "Plan details require billing access"}
          </Typography>
          <Typography>
            Trial ends: {summary.subscription?.trial_ends_at || "Not set"} ·
            Billing period ends:{" "}
            {summary.subscription?.current_period_end || "Not set"}
          </Typography>
          {allowed("organizations.manage") && summary.subscription && (
            <Button
              disabled={summary.archived}
              onClick={() => {
                setAction(
                  summary.subscription?.status === "SUSPENDED"
                    ? "resume"
                    : "suspend",
                );
                setReason("");
              }}
            >
              Review organization{" "}
              {summary.subscription.status === "SUSPENDED"
                ? "resumption"
                : "suspension"}
            </Button>
          )}
          <Alert severity="info">
            Operational holds preserve data and commercial terms. Resumption
            only restores a hold created here; it does not extend trials, grant
            paid access or bypass billing recovery.
          </Alert>
        </>
      )}
      {tab === "applications" && (
        <PlatformApplications organization={organization} />
      )}
      {tab === "lifecycle" && (
        <PlatformOrganizationLifecycle
          organization={organization}
          subscription={summary?.subscription || null}
          onChanged={() => setRevision((value) => value + 1)}
        />
      )}
      {tab === "structure" && <PlatformStructure organization={organization} />}
      {tab === "subscription" && (
        <PlatformSubscriptionChanges
          organization={organization}
          subscription={summary?.subscription || null}
          onChanged={() => setRevision((value) => value + 1)}
        />
      )}
      {tab === "tickets" && <PlatformTickets organization={organization} />}
      {tab === "integrations" && (
        <PlatformIntegrationHub organization={organization} />
      )}
      {tab === "usage" && <PlatformUsage organization={organization} />}
      {(["users", "billing", "audit"] as const).map(
        (resource) =>
          tab === resource && (
            <PlatformWorkspace
              key={resource}
              resource={resource}
              organization={organization}
            />
          ),
      )}
      <Dialog
        open={!!action}
        onClose={() => {
          if (!busy) setAction("");
        }}
      >
        <DialogTitle>Confirm organization {action}</DialogTitle>
        <DialogContent>
          <Stack spacing={2}>
            {error && <Alert severity="error">{error}</Alert>}
            <Typography>
              {summary?.name} · Current status: {summary?.subscription?.status}.
              All workspace users are affected.
            </Typography>
            <TextField
              label="Organization action justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setAction("")}>
            Cancel
          </Button>
          <Button
            disabled={busy || reason.trim().length < 8}
            onClick={() => void changeLifecycle()}
          >
            Confirm organization change
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
