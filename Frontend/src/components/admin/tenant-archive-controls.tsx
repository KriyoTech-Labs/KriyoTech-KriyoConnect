"use client";

import { useEffect, useRef, useState } from "react";
import { Alert, Button, Checkbox, FormControlLabel, Stack, Typography } from "@mui/material";
import { API_URL, apiFetch } from "@/lib/api";

type ArchiveJob = {
  id: string;
  status: "COMMITTED" | "COMPLETED" | "FAILED";
  expires_at: string;
  includes_files: boolean;
  datasets?: number;
  file_counts?: { included: number; omitted: number };
  size_bytes?: number;
  error?: string;
};

async function readArchiveResponse<T>(response: Response): Promise<T> {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "The archive request failed.");
  return data;
}

export function TenantArchiveControls({
  tenant,
  reason,
  authorized,
  onQueued,
  onRestore,
}: {
  tenant: string;
  reason: string;
  authorized: boolean;
  onQueued: () => void;
  onRestore?: (archiveId: string) => void;
}) {
  const [files, setFiles] = useState(true);
  const [job, setJob] = useState<ArchiveJob>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const requestKey = useRef<string | undefined>(undefined);
  const validTenant = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(tenant);

  useEffect(() => {
    requestKey.current = undefined;
    setJob(undefined);
    setError("");
    if (!validTenant) return;
    const control = new AbortController();
    void apiFetch(`/platform/tenant-archives?tenant_id=${encodeURIComponent(tenant)}`, {
      signal: control.signal,
    })
      .then((response) => readArchiveResponse<{ results: ArchiveJob[] }>(response))
      .then(({ results }) => {
        if (!control.signal.aborted) setJob((current) => current ?? results[0]);
      })
      .catch((failure: Error) => {
        if (!control.signal.aborted) setError(failure.message);
      });
    return () => control.abort();
  }, [tenant, validTenant]);

  const jobId = job?.id;
  const pending = job?.status === "COMMITTED";
  useEffect(() => {
    if (!jobId || !pending) return;
    const control = new AbortController();
    const timer = window.setInterval(() => {
      void apiFetch(`/platform/tenant-archives/${jobId}`, { signal: control.signal })
        .then((response) => response.status === 404 ? null : readArchiveResponse<ArchiveJob>(response))
        .then((current) => {
          if (control.signal.aborted) return;
          setError("");
          if (current) setJob(current);
          else setJob((previous) => previous && {
            ...previous,
            status: "FAILED",
            error: "This archive request has expired. Create a new export.",
          });
        })
        .catch((failure: Error) => {
          if (!control.signal.aborted) setError(failure.message);
        });
    }, 4000);
    return () => {
      control.abort();
      window.clearInterval(timer);
    };
  }, [jobId, pending]);

  async function queue() {
    setBusy(true);
    setError("");
    requestKey.current ??= crypto.randomUUID();
    try {
      const response = await apiFetch("/platform/tenant-archives", {
        method: "POST",
        body: JSON.stringify({
          tenant_id: tenant,
          idempotency_key: requestKey.current,
          reason,
          confirm: true,
          include_files: files,
        }),
      });
      setJob(await readArchiveResponse<ArchiveJob>(response));
      requestKey.current = undefined;
      onQueued();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function download() {
    if (!job) return;
    setBusy(true);
    setError("");
    try {
      const path = `/platform/tenant-archives/${job.id}`;
      const response = await apiFetch(`${path}/ticket`, { method: "POST" });
      const { ticket } = await readArchiveResponse<{ ticket: string }>(response);
      const form = document.createElement("form");
      form.method = "post";
      form.action = `${API_URL}${path}/download`;
      form.target = "_blank";
      form.rel = "noopener";
      form.hidden = true;
      const field = document.createElement("input");
      field.type = "hidden";
      field.name = "ticket";
      field.value = ticket;
      form.append(field);
      document.body.append(form);
      form.submit();
      form.remove();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Stack spacing={1}>
      <Typography variant="h6">Tenant ERP archive</Typography>
      <Typography variant="body2">
        Export large workspaces as a ZIP with a signed manifest. Use a completed
        archive or upload a saved ZIP to restore selected records.
      </Typography>
      <FormControlLabel
        label="Include tenant files in the ZIP"
        control={
          <Checkbox checked={files} disabled={busy} onChange={(_, value) => {
            requestKey.current = undefined;
            setFiles(value);
          }} />
        }
      />
      <Button
        disabled={!validTenant || !authorized || reason.trim().length < 8 || busy || pending}
        onClick={() => void queue()}
      >
        Create tenant ERP archive
      </Button>
      {error && <Alert severity="error">{error}</Alert>}
      {pending && <Alert severity="info">The export worker is preparing the archive.</Alert>}
      {job?.status === "FAILED" && <Alert severity="error">{job.error}</Alert>}
      {job?.status === "COMPLETED" && (
        <>
          <Alert severity={job.file_counts?.omitted ? "warning" : "success"}>
            Archive ready · {job.datasets} datasets ·{" "}
            {Math.max(0.1, (job.size_bytes ?? 0) / 1024 ** 2).toFixed(1)} MiB
            {job.includes_files && ` · ${job.file_counts?.included ?? 0} files included`}
            {Boolean(job.file_counts?.omitted) &&
              ` · ${job.file_counts?.omitted} files omitted. See the file index for details.`}
          </Alert>
          <Button disabled={busy} onClick={() => void download()}>
            Download tenant ERP ZIP
          </Button>
          {onRestore && (
            <Button disabled={busy} onClick={() => onRestore(job.id)}>
              Use archive for selective restore
            </Button>
          )}
        </>
      )}
    </Stack>
  );
}
