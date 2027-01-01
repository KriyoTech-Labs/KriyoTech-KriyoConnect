"use client";
import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  FormControlLabel,
  Paper,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
import { PlatformAccountingRecovery } from "./platform-accounting-recovery";
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformDatabase() {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("database.read");
  const [summary, setSummary] = useState<Record<string, unknown> | null>(null),
    [backups, setBackups] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState(""),
    [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    setError("");
    apiFetch("/platform/database", {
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
    apiFetch("/platform/database/backups", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => response.json())
      .then((data) => {
        if (!controller.signal.aborted) setBackups(data);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [canRead, revision]);
  if (!canRead)
    return (
      <Alert severity="warning">
        Database monitoring permission is required.
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Database and backup monitoring</Typography>
      <Button onClick={() => setRevision((value) => value + 1)}>
        Refresh observations
      </Button>
      {error && <Alert severity="error">{error}</Alert>}
      <Alert severity="info">
        Database observations and RDS snapshot metadata are read-only. Tenant
        restoration remains unavailable until a tested tenant-specific recovery
        procedure is approved.
      </Alert>
      {summary && (
        <Paper sx={{ p: 3 }}>
          {Object.entries(summary).map(([key, value]) => (
            <Typography key={key}>
              {key.replaceAll("_", " ")}:{" "}
              {value === null
                ? "Unavailable for this database backend"
                : String(value)}
            </Typography>
          ))}
        </Paper>
      )}
      {backups && (
        <>
          <Alert severity={backups.status === "OBSERVED" ? "info" : "warning"}>
            AWS RDS snapshot source: {String(backups.status)}
          </Alert>
          {Array.isArray(backups.snapshots) &&
            backups.snapshots.map(
              (snapshot: Record<string, unknown>, index: number) => (
                <Paper key={String(snapshot.identifier || index)} sx={{ p: 2 }}>
                  {Object.entries(snapshot).map(([key, value]) => (
                    <Typography key={key}>
                      {key}: {String(value)}
                    </Typography>
                  ))}
                </Paper>
              ),
            )}
        </>
      )}
    </Stack>
  );
}
type Export = {
  id: string;
  tenant_id: string;
  status: string;
  expires_at: string;
};
export function PlatformExports() {
  const identity = usePlatformIdentity(),
    canExport = !!identity?.capabilities.includes("data.export");
  const [rows, setRows] = useState<Export[]>([]),
    [revision, setRevision] = useState(0),
    [error, setError] = useState("");
  const [tenant, setTenant] = useState(""),
    [reason, setReason] = useState(""),
    [confirm, setConfirm] = useState(false),
    [busy, setBusy] = useState(false);
  const operation = useRef({ payload: "", key: "" });
  useEffect(() => {
    if (!canExport) return;
    const controller = new AbortController();
    apiFetch("/platform/exports", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setRows(data.results);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [canExport, revision]);
  async function create() {
    const payload = JSON.stringify({ tenant_id: tenant, reason, confirm });
    if (operation.current.payload !== payload)
      operation.current = { payload, key: crypto.randomUUID() };
    setBusy(true);
    setError("");
    try {
      await read(
        await apiFetch("/platform/exports", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            tenant_id: tenant,
            reason,
            confirm,
            idempotency_key: operation.current.key,
          }),
        }),
      );
      setConfirm(false);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function download(row: Export) {
    setError("");
    try {
      const response = await apiFetch(`/platform/exports/${row.id}/download`, {
        cache: "no-store",
      });
      if (!response.ok) {
        await read(response);
        return;
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `organization-${row.tenant_id}-metadata.json`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (reason) {
      setError((reason as Error).message);
    }
  }
  if (!canExport)
    return (
      <Alert severity="warning">Elevated export capability is required.</Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Organization metadata exports</Typography>
      <Alert severity="warning">
        Exports contain organization, membership, branch and legal-company
        metadata. They exclude customer business documents and credentials.
        Creation and download require MFA completed within ten minutes. Access
        expires after ten minutes.
      </Alert>
      {error && <Alert severity="error">{error}</Alert>}
      <TextField
        label="Organization ID for metadata export"
        value={tenant}
        onChange={(event) => setTenant(event.target.value)}
      />
      <TextField
        label="Export justification"
        value={reason}
        onChange={(event) => setReason(event.target.value)}
      />
      <FormControlLabel
        control={
          <Switch
            checked={confirm}
            onChange={(event) => setConfirm(event.target.checked)}
          />
        }
        label="I confirm this authorized metadata export, including membership email addresses"
      />
      <Button
        disabled={busy || !confirm || !tenant || reason.trim().length < 8}
        onClick={() => void create()}
      >
        Create metadata export
      </Button>
      {rows.map((row) => (
        <Paper key={row.id} sx={{ p: 2 }}>
          <Typography>
            {row.tenant_id} · {row.status} · Expires {row.expires_at}
          </Typography>
          <Button
            disabled={new Date(row.expires_at).getTime() <= Date.now()}
            onClick={() => void download(row)}
          >
            Download metadata JSON
          </Button>
        </Paper>
      ))}
      <PlatformAccountingRecovery />
    </Stack>
  );
}
