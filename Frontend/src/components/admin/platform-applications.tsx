"use client";
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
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
import { PlatformRollout } from "./platform-rollout";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
type App = {
  key: string;
  name: string;
  version: string;
  release_status: string;
  dependencies: string[];
  required_permissions: string[];
  configuration_schema: unknown;
  configuration?: unknown;
  entitlement?: { enabled: boolean; blocked_by?: string };
};
async function data(response: Response) {
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || JSON.stringify(result));
  return result;
}
export function PlatformApplications({
  organization = "",
  initialQuery = "",
}: {
  organization?: string;
  initialQuery?: string;
}) {
  const identity = usePlatformIdentity();
  const canRead = !!identity?.capabilities.includes("applications.read");
  const canManage = !!identity?.capabilities.includes("applications.manage");
  const [tenant, setTenant] = useState(organization),
    [scope, setScope] = useState(organization);
  const [query, setQuery] = useState(initialQuery),
    [search, setSearch] = useState(initialQuery);
  const [rows, setRows] = useState<App[]>([]),
    [count, setCount] = useState(0),
    [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0),
    [busy, setBusy] = useState(true),
    [saving, setSaving] = useState(false);
  const [error, setError] = useState(""),
    [selected, setSelected] = useState<App | null>(null);
  const [definition, setDefinition] = useState("{}"),
    [configuration, setConfiguration] = useState("{}");
  const [enabled, setEnabled] = useState(false),
    [reason, setReason] = useState("");
  useEffect(() => {
    if (!canRead) {
      setBusy(false);
      return;
    }
    const controller = new AbortController();
    setBusy(true);
    setError("");
    const path = scope
      ? `/platform/organizations/${encodeURIComponent(scope)}/applications`
      : "/platform/applications";
    apiFetch(
      `${path}?${new URLSearchParams({ page: String(page), q: search })}`,
      { signal: controller.signal, cache: "no-store" },
    )
      .then(data)
      .then((result) => {
        if (!controller.signal.aborted) {
          setRows(result.results);
          setCount(result.count);
        }
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [scope, search, page, revision, canRead]);
  function open(row: App) {
    setSelected(row);
    setError("");
    setReason("");
    setEnabled(!!row.entitlement?.enabled);
    setConfiguration(JSON.stringify(row.configuration || {}, null, 2));
    setDefinition(
      JSON.stringify(
        {
          version: row.version,
          release_status: row.release_status,
          dependencies: row.dependencies,
          required_permissions: row.required_permissions,
          configuration_schema: row.configuration_schema,
        },
        null,
        2,
      ),
    );
  }
  async function save() {
    if (!selected) return;
    setSaving(true);
    setError("");
    try {
      const payload = scope
        ? { enabled, configuration: JSON.parse(configuration), reason }
        : { ...JSON.parse(definition), reason };
      const path = scope
        ? `/platform/organizations/${scope}/applications/${selected.key}`
        : `/platform/applications/${selected.key}`;
      await data(
        await apiFetch(path, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }),
      );
      setSelected(null);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setSaving(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">
        Application registry permission is required.
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Applications and entitlements</Typography>
      <Alert severity="info">
        Dependencies and rollouts are enforced by backend entitlement checks.
        Disabling an application preserves business data. Configuration accepts
        a restricted JSON schema; credentials are prohibited.
      </Alert>
      <Stack
        component="form"
        direction={{ xs: "column", md: "row" }}
        spacing={2}
        onSubmit={(event) => {
          event.preventDefault();
          setPage(1);
          setScope(tenant.trim());
          setSearch(query);
        }}
      >
        <TextField
          label="Organization ID (empty for global catalog)"
          value={tenant}
          onChange={(event) => setTenant(event.target.value)}
          sx={{ minWidth: 300 }}
        />
        <TextField
          label="Search applications"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <Button type="submit">Apply scope</Button>
      </Stack>
      {error && !selected && <Alert severity="error">{error}</Alert>}
      {busy ? (
        <Skeleton height={240} />
      ) : (
        <TableContainer component={Paper}>
          <Table aria-label="Application management">
            <TableHead>
              <TableRow>
                {[
                  "Application",
                  "Version",
                  "Release",
                  "Dependencies",
                  ...(scope ? ["Entitlement"] : []),
                  "Actions",
                ].map((label) => (
                  <TableCell key={label}>{label}</TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.key}>
                  <TableCell>
                    {row.name}
                    <Typography variant="caption" component="div">
                      {row.key}
                    </Typography>
                  </TableCell>
                  <TableCell>{row.version || "Unspecified"}</TableCell>
                  <TableCell>{row.release_status}</TableCell>
                  <TableCell>{row.dependencies.join(", ") || "None"}</TableCell>
                  {scope && (
                    <TableCell>
                      {row.entitlement?.enabled ? "Enabled" : "Disabled"}
                      {row.entitlement?.blocked_by && (
                        <Typography variant="caption">
                          {row.entitlement.blocked_by}
                        </Typography>
                      )}
                    </TableCell>
                  )}
                  <TableCell>
                    <Button onClick={() => open(row)}>
                      {canManage ? "Configure" : "View definition"}
                    </Button>
                    {!scope && (
                      <PlatformRollout
                        application={row.key}
                        canManage={canManage}
                      />
                    )}
                  </TableCell>
                </TableRow>
              ))}
              {!rows.length && (
                <TableRow>
                  <TableCell colSpan={6}>No applications found.</TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </TableContainer>
      )}
      <Stack direction="row" spacing={2}>
        <Typography>
          {count} applications · Page {page}
        </Typography>
        <Button
          disabled={page <= 1}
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
      </Stack>
      <Dialog
        open={!!selected}
        onClose={() => {
          if (!saving) setSelected(null);
        }}
        fullWidth
        maxWidth="md"
      >
        <DialogTitle>
          {selected?.name} ·{" "}
          {scope ? "Tenant configuration" : "Application definition"}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {scope ? (
              <>
                <FormControlLabel
                  control={
                    <Switch
                      checked={enabled}
                      disabled={!canManage || saving}
                      onChange={(event) => setEnabled(event.target.checked)}
                    />
                  }
                  label="Application enabled"
                />
                <TextField
                  label="Configuration JSON"
                  multiline
                  minRows={5}
                  value={configuration}
                  disabled={!canManage || saving}
                  onChange={(event) => setConfiguration(event.target.value)}
                />
                <Typography variant="caption">
                  Schema: {JSON.stringify(selected?.configuration_schema)}
                </Typography>
              </>
            ) : (
              <TextField
                label="Application definition JSON"
                multiline
                minRows={12}
                value={definition}
                disabled={!canManage || saving}
                onChange={(event) => setDefinition(event.target.value)}
              />
            )}
            {canManage && (
              <TextField
                label="Change justification"
                value={reason}
                disabled={saving}
                onChange={(event) => setReason(event.target.value)}
                helperText="At least 8 characters. This change is audited."
              />
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={saving} onClick={() => setSelected(null)}>
            Close
          </Button>
          {canManage && (
            <Button
              disabled={saving || reason.trim().length < 8}
              onClick={() => void save()}
            >
              Confirm application change
            </Button>
          )}
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
