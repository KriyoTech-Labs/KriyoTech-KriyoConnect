"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import Link from "next/link";
import { PlatformOperationalControls } from "./platform-operational-controls";
import { PlatformMonitoring } from "./platform-monitoring";
import { PlatformAnnouncementComposer } from "./platform-announcement-composer";
import { apiFetch } from "@/lib/api";
import { PlatformProvisioning } from "./platform-provisioning";
import { usePlatformIdentity } from "@/components/admin/platform-context";

type Row = Record<string, unknown>;
type Resource =
  | "organizations"
  | "applications"
  | "access"
  | "support"
  | "audit"
  | "plans"
  | "billing"
  | "infrastructure"
  | "usage"
  | "users"
  | "security"
  | "integrations"
  | "automation"
  | "ai-agents"
  | "ai-executions"
  | "announcements";
const definitions: Record<
  Resource,
  { title: string; path: string; capability: string; columns: string[] }
> = {
  users: {
    title: "Global users",
    path: "users",
    capability: "users.read",
    columns: [
      "email",
      "name",
      "active",
      "membership_count",
      "platform_staff",
      "last_login",
    ],
  },
  integrations: {
    title: "Integration connections",
    path: "integrations",
    capability: "integrations.read",
    columns: [
      "organization",
      "provider",
      "name",
      "enabled",
      "credentials_configured",
      "tested_at",
      "has_error",
    ],
  },
  automation: {
    title: "Scheduled automation",
    path: "automation",
    capability: "automation.read",
    columns: ["name", "task", "enabled", "last_run_at", "run_count"],
  },
  "ai-agents": {
    title: "AI agent governance",
    path: "ai-agents",
    capability: "automation.read",
    columns: [
      "organization",
      "name",
      "provider",
      "model",
      "active",
      "human_approval",
      "status",
    ],
  },
  "ai-executions": {
    title: "AI execution usage",
    path: "ai-executions",
    capability: "automation.read",
    columns: [
      "tenant_id",
      "agent",
      "status",
      "input_tokens",
      "output_tokens",
      "total_tokens",
      "started_at",
    ],
  },
  announcements: {
    title: "Announcements and notifications",
    path: "announcements",
    capability: "notifications.read",
    columns: [
      "title",
      "audience",
      "priority",
      "active",
      "publish_at",
      "delivery_completed_at",
    ],
  },
  usage: {
    title: "Usage and limits",
    path: "usage",
    capability: "usage.read",
    columns: [
      "organization",
      "metric",
      "used",
      "reserved",
      "limit",
      "period_start",
      "period_end",
    ],
  },
  organizations: {
    title: "Organizations",
    path: "organizations",
    capability: "organizations.read",
    columns: ["name", "workspace_key", "status", "created_at"],
  },
  applications: {
    title: "Application registry",
    path: "applications",
    capability: "applications.read",
    columns: ["name", "key", "category", "active"],
  },
  access: {
    title: "Users and permissions",
    path: "access",
    capability: "access.manage",
    columns: ["email", "role", "active", "capabilities"],
  },
  support: {
    title: "Customer support access",
    path: "support-sessions",
    capability: "support.request",
    columns: ["organization", "status", "expires_at", "read_only"],
  },
  audit: {
    title: "Audit logs",
    path: "audit",
    capability: "audit.read",
    columns: [
      "action",
      "actor_role",
      "tenant_id",
      "resource_type",
      "created_at",
    ],
  },
  plans: {
    title: "Subscription plans",
    path: "plans",
    capability: "billing.read",
    columns: [
      "name",
      "active",
      "currency",
      "monthly_minor_units",
      "annual_minor_units",
      "trial_days",
    ],
  },
  billing: {
    title: "Platform subscription invoices",
    path: "billing",
    capability: "billing.read",
    columns: [
      "organization",
      "invoice_number",
      "status",
      "total_minor_units",
      "currency",
      "due_date",
    ],
  },
  infrastructure: {
    title: "Infrastructure incidents",
    path: "infrastructure",
    capability: "infrastructure.read",
    columns: ["service", "status", "started_at", "recovered_at"],
  },
  security: {
    title: "Security incidents",
    path: "security",
    capability: "security.read",
    columns: ["alert_type", "severity", "resolved", "created_at"],
  },
};

async function readResponse(response: Response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok)
    throw new Error(
      data.detail ||
        data.error ||
        JSON.stringify(data) ||
        "The request failed.",
    );
  return data;
}
function display(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.join(", ");
  return String(value);
}

export function PlatformWorkspace({
  resource,
  initialQuery = "",
  organization = "",
}: {
  resource: Resource;
  initialQuery?: string;
  organization?: string;
}) {
  const definition = definitions[resource];
  const identity = usePlatformIdentity();
  const [rows, setRows] = useState<Row[]>([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState(initialQuery);
  const [search, setSearch] = useState(initialQuery);
  const [status, setStatus] = useState("");
  const [archived, setArchived] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const [dialog, setDialog] = useState(false);
  const [selected, setSelected] = useState<Row | null>(null);
  const [capabilities, setCapabilities] = useState<string[]>([]);
  const [capability, setCapability] = useState("");
  const [allowed, setAllowed] = useState(false);
  const [reason, setReason] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [minutes, setMinutes] = useState(30);
  const [saving, setSaving] = useState(false);
  const permitted = !!identity?.capabilities.includes(definition.capability);
  const load = useCallback(
    async (signal: AbortSignal) => {
      if (!permitted) {
        setBusy(false);
        return;
      }
      setBusy(true);
      setError("");
      try {
        const parameters = new URLSearchParams({
          page: String(page),
          page_size: "25",
          q: search,
        });
        if (status && resource === "organizations")
          parameters.set("status", status);
        if (organization) parameters.set("tenant_id", organization);
        if (resource === "organizations")
          parameters.set("archived", String(archived));
        const data = await readResponse(
          await apiFetch(`/platform/${definition.path}?${parameters}`, {
            signal,
            cache: "no-store",
          }),
        );
        if (signal.aborted) return;
        setRows(resource === "access" ? data.staff : data.results);
        setCount(resource === "access" ? data.staff.length : data.count);
        if (data.capabilities)
          setCapabilities(
            data.capabilities.filter(
              (value: string) => value !== "access.manage",
            ),
          );
      } catch (reason) {
        if (!signal.aborted) setError((reason as Error).message);
      } finally {
        if (!signal.aborted) setBusy(false);
      }
    },
    [
      definition.path,
      permitted,
      page,
      search,
      status,
      resource,
      organization,
      archived,
    ],
  );
  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, revision]);
  if (!permitted)
    return (
      <Alert severity="warning">
        This account does not have the required platform capability.
      </Alert>
    );
  async function mutate(path: string, method: string, data?: Row) {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const response = await apiFetch(path, {
        method,
        headers: { "Content-Type": "application/json" },
        body: data ? JSON.stringify(data) : undefined,
      });
      if (response.status !== 204) await readResponse(response);
      setDialog(false);
      setSelected(null);
      setReason("");
      setRevision((value) => value + 1);
      setNotice(
        resource === "access"
          ? "Permission updated. The affected staff member must sign in again."
          : "Support access updated.",
      );
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <Stack spacing={3}>
      <Stack
        direction="row"
        sx={{
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 2,
        }}
      >
        <Typography variant="h4">{definition.title}</Typography>
        {resource === "announcements" &&
          identity?.capabilities.includes("notifications.manage") && (
            <PlatformAnnouncementComposer
              onCreated={() => setRevision((value) => value + 1)}
            />
          )}
        {resource === "organizations" &&
          identity?.capabilities.includes("organizations.provision") && (
            <PlatformProvisioning
              onCreated={() => {
                setPage(1);
                setRevision((value) => value + 1);
                setNotice("Organization created and owner invitation queued.");
              }}
            />
          )}
        {resource === "support" && (
          <Button
            variant="contained"
            onClick={() => {
              setSelected(null);
              setDialog(true);
            }}
          >
            Request access
          </Button>
        )}
      </Stack>
      {resource === "support" && (
        <Alert severity="info">
          Access is read-only, requires approval from a separate customer owner,
          and lasts at most 60 minutes. Approved sessions show operational
          summaries only.
        </Alert>
      )}
      {resource === "applications" && (
        <Alert severity="info">
          This registry uses the existing feature catalog. Availability in the
          catalog does not grant an organization access.
        </Alert>
      )}
      {resource === "billing" && (
        <Alert severity="info">
          Amounts are shown in minor units with each invoice&apos;s recorded
          currency.
        </Alert>
      )}
      {resource === "infrastructure" && (
        <Alert severity="info">
          These are recorded incidents from the existing health monitor. An
          empty list does not establish current service availability.
        </Alert>
      )}
      {error && (
        <Alert
          severity="error"
          action={
            <Button
              color="inherit"
              onClick={() => setRevision((value) => value + 1)}
            >
              Retry
            </Button>
          }
        >
          {error}
        </Alert>
      )}
      {notice && <Alert severity="success">{notice}</Alert>}
      {resource !== "access" && resource !== "support" && (
        <Stack
          component="form"
          direction={{ xs: "column", sm: "row" }}
          sx={{ gap: 2 }}
          onSubmit={(event) => {
            event.preventDefault();
            setPage(1);
            setSearch(query);
          }}
        >
          <TextField
            label={resource === "audit" ? "Search action" : "Search"}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            size="small"
          />
          {resource === "organizations" && (
            <TextField
              select
              label="Lifecycle"
              size="small"
              value={status}
              onChange={(event) => {
                setPage(1);
                setStatus(event.target.value);
              }}
              sx={{ minWidth: 180 }}
            >
              <MenuItem value="">All</MenuItem>
              {[
                "ONBOARDING",
                "TRIAL",
                "ACTIVE",
                "PAST_DUE",
                "GRACE_PERIOD",
                "SUSPENDED",
                "CANCELLED",
              ].map((value) => (
                <MenuItem key={value} value={value}>
                  {value.replaceAll("_", " ")}
                </MenuItem>
              ))}
            </TextField>
          )}
          {resource === "organizations" && (
            <FormControlLabel
              label="Archived organizations"
              control={
                <Switch
                  checked={archived}
                  onChange={(event) => {
                    setPage(1);
                    setArchived(event.target.checked);
                  }}
                />
              }
            />
          )}
          <Button type="submit" variant="outlined">
            Search
          </Button>
        </Stack>
      )}
      {busy ? (
        <Stack spacing={1}>
          {[1, 2, 3].map((value) => (
            <Skeleton key={value} height={65} />
          ))}
        </Stack>
      ) : (
        !error && (
          <>
            <TableContainer component={Paper}>
              <Table aria-label={definition.title}>
                <TableHead>
                  <TableRow>
                    {definition.columns.map((column) => (
                      <TableCell key={column}>
                        {column.replaceAll("_", " ")}
                      </TableCell>
                    ))}
                    {[
                      "access",
                      "support",
                      "organizations",
                      "automation",
                      "ai-agents",
                      "announcements",
                      "users",
                    ].includes(resource) && <TableCell>Actions</TableCell>}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {rows.map((row, index) => (
                    <TableRow key={String(row.id || row.key || index)}>
                      {definition.columns.map((column) => (
                        <TableCell
                          key={column}
                          sx={{ maxWidth: 330, overflowWrap: "anywhere" }}
                        >
                          {display(row[column])}
                        </TableCell>
                      ))}
                      {[
                        "automation",
                        "ai-agents",
                        "announcements",
                        "users",
                      ].includes(resource) && (
                        <TableCell>
                          <PlatformOperationalControls
                            resource={resource}
                            row={row}
                            onChanged={() => setRevision((value) => value + 1)}
                          />
                        </TableCell>
                      )}
                      {resource === "access" && (
                        <TableCell>
                          <Button
                            onClick={() => {
                              setSelected(row);
                              setCapability("");
                              setDialog(true);
                            }}
                          >
                            Change permission
                          </Button>
                        </TableCell>
                      )}
                      {resource === "organizations" && (
                        <TableCell>
                          <Button
                            component={Link}
                            href={`/admin-console/tools/organization?organization=${row.id}`}
                          >
                            Open organization
                          </Button>
                          <Button
                            onClick={async () => {
                              try {
                                setSelected(
                                  await readResponse(
                                    await apiFetch(
                                      `/platform/organizations/${row.id}`,
                                      { cache: "no-store" },
                                    ),
                                  ),
                                );
                                setDialog(true);
                              } catch (reason) {
                                setError((reason as Error).message);
                              }
                            }}
                          >
                            View overview
                          </Button>
                          {identity?.capabilities.includes(
                            "applications.read",
                          ) && (
                            <Button
                              component={Link}
                              href={`/admin-console/tools/applications?organization=${row.id}`}
                            >
                              Applications
                            </Button>
                          )}
                          <Button
                            component={Link}
                            href={`/admin-console/tools/structure?organization=${row.id}`}
                          >
                            Company structure
                          </Button>
                        </TableCell>
                      )}
                      {resource === "support" && (
                        <TableCell>
                          <Stack direction="row">
                            <Button
                              disabled={row.status !== "APPROVED"}
                              onClick={async () => {
                                try {
                                  setSelected(
                                    await readResponse(
                                      await apiFetch(
                                        `/platform/support-sessions/${row.id}`,
                                        { cache: "no-store" },
                                      ),
                                    ),
                                  );
                                  setDialog(true);
                                } catch (reason) {
                                  setError((reason as Error).message);
                                }
                              }}
                            >
                              View summary
                            </Button>
                            <Button
                              disabled={
                                row.status === "REVOKED" ||
                                row.status === "EXPIRED"
                              }
                              onClick={() => {
                                setSelected(row);
                                setDialog(true);
                              }}
                            >
                              Revoke
                            </Button>
                          </Stack>
                        </TableCell>
                      )}
                    </TableRow>
                  ))}
                  {!rows.length && (
                    <TableRow>
                      <TableCell colSpan={definition.columns.length + 1}>
                        No records found.
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </TableContainer>
            {resource !== "access" && (
              <Stack
                direction="row"
                sx={{ justifyContent: "space-between", alignItems: "center" }}
              >
                <Typography variant="body2">
                  {count} records · Page {page}
                </Typography>
                <Box>
                  <Button
                    disabled={page === 1}
                    onClick={() => setPage((value) => value - 1)}
                  >
                    Previous
                  </Button>
                  <Button
                    disabled={page * 25 >= count}
                    onClick={() => setPage((value) => value + 1)}
                  >
                    Next
                  </Button>
                </Box>
              </Stack>
            )}
          </>
        )
      )}
      <Dialog
        open={dialog}
        onClose={() => {
          if (!saving) setDialog(false);
        }}
        fullWidth
        maxWidth="sm"
      >
        <DialogTitle>
          {resource === "access"
            ? "Change platform capability"
            : resource === "organizations"
              ? "Organization overview"
              : selected?.support_session_id
                ? "Active read-only support session"
                : selected
                  ? "Revoke support session"
                  : "Request customer approval"}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {resource === "access" ? (
              <>
                <Typography>{display(selected?.email)}</Typography>
                <TextField
                  select
                  label="Capability"
                  value={capability}
                  onChange={(event) => setCapability(event.target.value)}
                >
                  {capabilities.map((value) => (
                    <MenuItem key={value} value={value}>
                      {value}
                    </MenuItem>
                  ))}
                </TextField>
                <FormControlLabel
                  control={
                    <Switch
                      checked={allowed}
                      onChange={(event) => setAllowed(event.target.checked)}
                    />
                  }
                  label="Allow capability"
                />
                <TextField
                  label="Justification"
                  multiline
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  helperText="At least 8 characters. The staff member’s active sessions will be revoked."
                />
              </>
            ) : resource === "organizations" || selected?.support_session_id ? (
              <>
                {selected?.support_session_id && (
                  <Alert severity="warning">
                    Support session active · Read-only · Expires{" "}
                    {display(selected.expires_at)}
                  </Alert>
                )}
                {Object.entries(selected || {}).map(([key, value]) => (
                  <Typography key={key} variant="body2">
                    <strong>{key.replaceAll("_", " ")}: </strong>
                    {typeof value === "object" && value
                      ? JSON.stringify(value)
                      : display(value)}
                  </Typography>
                ))}
              </>
            ) : selected ? (
              <Typography>
                Revoke access for {display(selected.organization)}? Further
                summary requests will be denied.
              </Typography>
            ) : (
              <>
                <TextField
                  label="Organization ID"
                  value={tenantId}
                  onChange={(event) => setTenantId(event.target.value)}
                />
                <TextField
                  label="Justification"
                  multiline
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  helperText="At least 12 characters; customer-visible."
                />
                <TextField
                  label="Duration in minutes"
                  type="number"
                  slotProps={{ htmlInput: { min: 5, max: 60 } }}
                  value={minutes}
                  onChange={(event) => setMinutes(Number(event.target.value))}
                />
              </>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={saving} onClick={() => setDialog(false)}>
            Close
          </Button>
          {resource === "access" && (
            <Button
              disabled={saving || !capability || reason.trim().length < 8}
              onClick={() =>
                void mutate("/platform/access", "PATCH", {
                  staff_id: selected?.id,
                  capability,
                  allowed,
                  reason,
                })
              }
            >
              Confirm change
            </Button>
          )}
          {resource === "support" && !selected?.support_session_id && (
            <Button
              disabled={
                saving ||
                (!selected &&
                  (reason.trim().length < 12 ||
                    !tenantId ||
                    minutes < 5 ||
                    minutes > 60))
              }
              onClick={() =>
                void (selected
                  ? mutate(
                      `/platform/support-sessions/${selected.id}`,
                      "DELETE",
                    )
                  : mutate("/platform/support-sessions", "POST", {
                      tenant_id: tenantId,
                      justification: reason,
                      minutes,
                    }))
              }
            >
              {selected ? "Revoke access" : "Request approval"}
            </Button>
          )}
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

export function PlatformOverview({ embedded = false }: { embedded?: boolean }) {
  const [data, setData] = useState<Row | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    apiFetch("/platform/overview", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(readResponse)
      .then((value) => {
        if (!controller.signal.aborted) setData(value);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [attempt]);
  if (error)
    return (
      <Alert
        severity="error"
        action={
          <Button onClick={() => setAttempt((value) => value + 1)}>
            Retry
          </Button>
        }
      >
        {error}
      </Alert>
    );
  if (!data) return <Skeleton height={240} />;
  return (
    <Stack spacing={3}>
      <Typography variant={embedded ? "h6" : "h4"}>
        {embedded ? "Customer activity" : "Platform overview"}
      </Typography>
      <Typography color="text.secondary">
        {embedded
          ? "Registered and active workspace users."
          : "Live organization lifecycle and registered-user counts."}
      </Typography>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: {
            xs: "1fr",
            sm: "repeat(2, 1fr)",
            lg: "repeat(5, 1fr)",
          },
          gap: 2,
        }}
      >
        {(embedded
          ? ["registered_users", "daily_active_users", "monthly_active_users"]
          : [
              "organizations",
              "registered_users",
              "active",
              "trial",
              "suspended",
              "daily_active_users",
              "monthly_active_users",
            ]
        ).map((key) => (
          <Paper key={key} sx={{ p: 3 }}>
            <Typography color="text.secondary" variant="body2">
              {key.replaceAll("_", " ")}
            </Typography>
            <Typography variant="h3">{display(data[key])}</Typography>
          </Paper>
        ))}
      </Box>
      <Alert severity="info">
        Activity counts cover successful authenticated requests through
        instrumented membership permissions. Monthly activity uses a rolling
        30-day window. Collection must be enabled by the operator; unavailable
        counts are not zero.
      </Alert>
      <Typography variant="caption">Updated {display(data.as_of)}</Typography>
      <PlatformMonitoring />
    </Stack>
  );
}
