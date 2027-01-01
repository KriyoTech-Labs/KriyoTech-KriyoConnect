"use client";

import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  FormControlLabel,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
import { TenantArchiveControls } from "./tenant-archive-controls";

type Snapshot = { id: string; expires_at: string; scope?: string };
type ArchiveSource = Snapshot & {
  status: "PREVIEW" | "COMMITTED" | "COMPLETED" | "FAILED";
  received: number;
  chunk_size: number;
  error?: string;
};
type Review = { fingerprint: string; export_id?: string };
type Preview = Review & {
  account_count: number;
  period_count: number;
  preserves_record_ids?: boolean;
  restored?: boolean;
};

async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}

export function PlatformAccountingRecovery() {
  const identity = usePlatformIdentity();
  const canRestore = identity?.capabilities.includes("data.restore");
  const [tenant, setTenant] = useState("");
  const [reason, setReason] = useState("");
  const [confirmExport, setConfirmExport] = useState(false);
  const [includeDocuments, setIncludeDocuments] = useState(false);
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [backup, setBackup] = useState<File>();
  const [zipSource, setZipSource] = useState<ArchiveSource>();
  const [uploadedPercent, setUploadedPercent] = useState<number>();
  const [verifyingSelection, setVerifyingSelection] = useState(false);
  const upload = useRef<{ file: File; tenant: string; source: ArchiveSource } | undefined>(undefined);
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [chart, setChart] = useState(true);
  const [calendar, setCalendar] = useState(true);
  const [preview, setPreview] = useState<Preview>();
  const [businessPreview, setBusinessPreview] = useState<Review & {
    company_count?: number;
    branch_count?: number;
    default_branch_id?: string | null;
    vendor_count: number;
    purchase_order_count: number;
    line_count: number;
    document_count: number;
    restored?: boolean;
  }>();
  const [companyIds, setCompanyIds] = useState("");
  const [branchIds, setBranchIds] = useState("");
  const [vendorIds, setVendorIds] = useState("");
  const [orderIds, setOrderIds] = useState("");
  const [documentIds, setDocumentIds] = useState("");
  const [workflowKind, setWorkflowKind] = useState("paid_invoice");
  const [workflowId, setWorkflowId] = useState("");
  const [workflowPreview, setWorkflowPreview] = useState<Review & {
    number: string;
    line_count: number;
    allocation_count?: number;
    payment_count?: number;
    existing_stock_movement_count?: number;
    total?: string;
    restored?: boolean;
  }>();
  const [journalId, setJournalId] = useState("");
  const [journalPreview, setJournalPreview] = useState<Review & {
    entry_number: string;
    date: string;
    currency: string;
    total_debit: string;
    line_count: number;
    source?: string;
    restored?: boolean;
  }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef({ tenant: "", request: "" });
  const zipRestore = snapshot?.scope === "tenant_zip_archive";
  const businessScope = zipRestore || snapshot?.scope === "tenant_business";
  const pendingZip = zipSource?.status === "COMMITTED" ? zipSource.id : undefined;

  useEffect(() => {
    if (!pendingZip) return;
    const control = new AbortController();
    const timer = window.setInterval(() => {
      void apiFetch(`/platform/archive-restore-sources/${pendingZip}`, { signal: control.signal })
        .then((response) => response.status === 404 ? { status: "FAILED", error: "The archive restore source has expired." } : read(response))
        .then((current: ArchiveSource) => {
          if (control.signal.aborted) return;
          setZipSource(current);
          if (current.status === "COMPLETED") setSnapshot(current);
          if (current.status === "FAILED") {
            upload.current = undefined;
            setError(current.error || "Could not verify the ZIP archive.");
          }
        })
        .catch((failure: Error) => {
          if (!control.signal.aborted) setError(failure.message);
        });
    }, 2500);
    return () => {
      control.abort();
      window.clearInterval(timer);
    };
  }, [pendingZip]);

  function resetPreviews() {
    setPreview(undefined);
    setBusinessPreview(undefined);
    setWorkflowPreview(undefined);
    setJournalPreview(undefined);
  }

  async function operation(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function create(business = false) {
    return operation(async () => {
      const scope = `${tenant}:${business}:${includeDocuments}`;
      if (key.current.tenant !== scope)
        key.current = { tenant: scope, request: crypto.randomUUID() };
      setSnapshot(
        await read(
          await apiFetch(
            business
              ? "/platform/tenant-business-exports"
              : "/platform/accounting-exports",
            {
              method: "POST",
              body: JSON.stringify({
                tenant_id: tenant,
                idempotency_key: key.current.request,
                include_documents: business ? includeDocuments : undefined,
                confirm: true,
                reason,
              }),
            },
          ),
        ),
      );
      setZipSource(undefined);
      resetPreviews();
      setConfirmExport(false);
      key.current = { tenant: "", request: "" };
    });
  }

  function download() {
    return operation(async () => {
      const response = await apiFetch(
        `/platform/accounting-exports/${snapshot!.id}/download`,
        { cache: "no-store" },
      );
      if (!response.ok) {
        await read(response);
        return;
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download =
        snapshot?.scope === "tenant_business"
          ? "tenant-business.json"
          : "tenant-accounting.json";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  function stage() {
    return operation(async () => {
      if (!backup) return;
      if (backup.name.toLowerCase().endsWith(".zip")) {
        await stageZip({ file: backup });
        return;
      }
      const body = new FormData();
      body.append("snapshot", backup);
      body.append("tenant_id", tenant);
      body.append("reason", reason);
      body.append("confirm", "true");
      setSnapshot(
        await read(
          await apiFetch("/platform/accounting-exports/stage", {
            method: "POST",
            body,
          }),
        ),
      );
      setZipSource(undefined);
      resetPreviews();
    });
  }

  async function stageZip(input: { file: File } | { archiveId: string }) {
    const endpoint = "/platform/archive-restore-sources";
    setSnapshot(undefined);
    setZipSource(undefined);
    resetPreviews();
    const file = "file" in input ? input.file : undefined;
    const previous = upload.current;
    let archive: ArchiveSource;
    if (file && previous?.file === file && previous.tenant === tenant) {
      archive = previous.source;
    } else {
      archive = await read(await apiFetch(endpoint, {
        method: "POST",
        body: JSON.stringify({
          tenant_id: tenant,
          reason,
          size_bytes: file?.size,
          archive_id: "archiveId" in input ? input.archiveId : undefined,
        }),
      }));
    }
    if (file && archive.status === "PREVIEW") {
      upload.current = { file, tenant, source: archive };
      try {
        while (archive.received < file.size) {
          const offset = archive.received;
          setUploadedPercent(Math.floor(100 * offset / file.size));
          const part = new FormData();
          part.append("offset", String(offset));
          part.append("chunk", file.slice(offset, offset + archive.chunk_size), "archive-part");
          const response = await apiFetch(`${endpoint}/${archive.id}/part`, { method: "POST", body: part });
          if (response.status === 404) upload.current = undefined;
          archive = await read(response);
          if (archive.received <= offset) throw new Error("The archive upload did not advance.");
          upload.current = { file, tenant, source: archive };
        }
        const response = await apiFetch(`${endpoint}/${archive.id}`, { method: "POST" });
        if (response.status === 404) upload.current = undefined;
        archive = await read(response);
      } finally {
        setUploadedPercent(undefined);
      }
    }
    upload.current = undefined;
    setZipSource(archive);
    if (archive.status === "COMPLETED") setSnapshot(archive);
    if (archive.status === "FAILED") setError(archive.error || "Could not verify the ZIP archive.");
  }

  async function reviewedRestore(
    kind: "accounting" | "business" | "journal" | "workflow",
    endpoint: string,
    selection: Record<string, string | string[]>,
    confirm: boolean,
    previous?: Review,
  ) {
    if (!snapshot) throw new Error("Choose a verified restore source.");
    let exportId = snapshot.id;
    if (zipRestore) {
      if (confirm) {
        if (!previous?.export_id) throw new Error("Preview the archive selection before confirming.");
        exportId = previous.export_id;
      } else {
        const path = `/platform/archive-restore-sources/${snapshot.id}/selection`;
        setVerifyingSelection(true);
        try {
          let projection = await read(await apiFetch(path, {
            method: "POST", body: JSON.stringify({ kind, selection: { ...selection, reason } }),
          }));
          while (projection.status === "COMMITTED") {
            await new Promise((resolve) => window.setTimeout(resolve, 1500));
            projection = await read(await apiFetch(`${path}/${projection.id}`, { cache: "no-store" }));
          }
          if (projection.status !== "COMPLETED")
            throw new Error(projection.error || "Could not verify the selected archive records.");
          exportId = projection.id;
        } finally {
          setVerifyingSelection(false);
        }
      }
    }
    const response = await apiFetch(endpoint, {
      method: "POST",
      body: JSON.stringify({
        ...selection, export_id: exportId, reason, confirm,
        fingerprint: confirm ? previous?.fingerprint : undefined,
      }),
    });
    return { ...await read(response), export_id: exportId };
  }

  function recoverJournal(confirm: boolean) {
    return operation(async () => {
      setJournalPreview(await reviewedRestore("journal", "/platform/journal-recovery",
        { journal_id: journalId.trim() }, confirm, journalPreview));
    });
  }

  function recoverWorkflowRecord(confirm: boolean) {
    return operation(async () => {
      setWorkflowPreview(await reviewedRestore("workflow", "/platform/workflow-record-recovery",
        { kind: workflowKind, record_id: workflowId.trim() }, confirm, workflowPreview));
    });
  }

  function restoreBusiness(confirm: boolean) {
    const ids = (value: string) => value.split(/[\s,]+/).filter(Boolean);
    return operation(async () => {
      setBusinessPreview(await reviewedRestore("business", "/platform/tenant-business-restore", {
        company_ids: ids(companyIds), branch_ids: ids(branchIds), vendor_ids: ids(vendorIds),
        purchase_order_ids: ids(orderIds), document_ids: ids(documentIds),
      }, confirm, businessPreview));
    });
  }

  function restore(confirm: boolean) {
    return operation(async () => {
      const sections = [
        ...(chart ? ["chart"] : []),
        ...(calendar ? ["calendar"] : []),
      ];
      setPreview(await reviewedRestore("accounting", "/platform/accounting-setup-restore",
        { source_company_id: source, target_company_id: target, sections }, confirm, preview));
    });
  }

  return (
    <Stack spacing={2}>
      <Typography variant="h5">
        Tenant data export and selective restore
      </Typography>
      <Typography>
        Export the selected tenant’s charts, calendars and journals as JSON.
        Restore selected chart and calendar setup into an empty company in the
        same tenant. The target book stays inactive and restored periods start
        open.
      </Typography>
      {error && <Alert severity="error">{error}</Alert>}
      <TextField
        label="Tenant ID for accounting export"
        value={tenant}
        onChange={(event) => {
          setTenant(event.target.value);
          setSnapshot(undefined);
          setZipSource(undefined);
          upload.current = undefined;
          resetPreviews();
        }}
        disabled={busy}
      />
      <TextField
        label="Accounting recovery justification"
        value={reason}
        onChange={(event) => setReason(event.target.value)}
        disabled={busy}
      />
      <FormControlLabel
        label="I authorize this export of tenant records"
        control={
          <Checkbox
            checked={confirmExport}
            onChange={(_, value) => setConfirmExport(value)}
            disabled={busy}
          />
        }
      />
      <Button
        disabled={busy || !confirmExport || !tenant || reason.trim().length < 8}
        onClick={() => void create()}
      >
        Create accounting snapshot
      </Button>
      <FormControlLabel
        label="Include verified document contents and supported private files (up to 8 MiB)"
        control={
          <Checkbox
            checked={includeDocuments}
            disabled={busy}
            onChange={(_, value) => setIncludeDocuments(value)}
          />
        }
      />
      <Button
        disabled={busy || !confirmExport || !tenant || reason.trim().length < 8}
        onClick={() => void create(true)}
      >
        Create tenant business snapshot
      </Button>
      <Typography variant="body2">
        Business snapshots include purchasing, finance, sales, fleet, HR and
        reconciliation records. The downloaded manifest lists covered datasets
        and file namespaces.
      </Typography>
      <TenantArchiveControls
        key={tenant}
        tenant={tenant}
        reason={reason}
        authorized={confirmExport && !busy}
        onQueued={() => setConfirmExport(false)}
        onRestore={canRestore && !busy && !pendingZip && reason.trim().length >= 8
          ? (archiveId) => void operation(() => stageZip({ archiveId }))
          : undefined}
      />
      {canRestore && (
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
          <input
            type="file"
            accept="application/json,.json,application/zip,.zip"
            aria-label="Saved accounting backup"
            disabled={busy}
            onChange={(event) => setBackup(event.target.files?.[0])}
          />
          <Button
            disabled={busy || !!pendingZip || !backup || !tenant || reason.trim().length < 8}
            onClick={() => void stage()}
          >
            Stage saved backup for restore
          </Button>
        </Stack>
      )}
      {uploadedPercent !== undefined && (
        <Alert severity="info">Uploading ZIP archive · {uploadedPercent}%</Alert>
      )}
      {pendingZip && <Alert severity="info">Verifying the uploaded ZIP manifest.</Alert>}
      {verifyingSelection && <Alert severity="info">Verifying the selected ZIP records and files.</Alert>}
      {snapshot && (
        <>
          {zipRestore ? (
            <Alert severity="success">ZIP manifest verified. Restore source expires {snapshot.expires_at}.</Alert>
          ) : (
            <>
              <Typography>Snapshot expires {snapshot.expires_at}</Typography>
              <Button disabled={busy} onClick={() => void download()}>
                {snapshot.scope === "tenant_business"
                  ? "Download tenant business JSON"
                  : "Download accounting JSON"}
              </Button>
            </>
          )}
          {canRestore && (
            <Stack spacing={1}>
              <Typography variant="h6">
                Recover a missing journal
              </Typography>
              <Typography>
                Recover a manual or eligible invoice, payment, or receipt
                journal into its original book as a draft for owner review.
              </Typography>
              <TextField
                label="Journal ID to recover"
                value={journalId}
                onChange={(event) => {
                  setJournalId(event.target.value);
                  setJournalPreview(undefined);
                }}
                disabled={busy}
              />
              <Button
                disabled={busy || !journalId.trim() || reason.trim().length < 8}
                onClick={() => void recoverJournal(false)}
              >
                Preview journal recovery
              </Button>
              {journalPreview && (
                <Alert severity={journalPreview.restored ? "success" : "info"}>
                  {journalPreview.restored
                    ? "Draft recovered"
                    : "Ready to recover"}{" "}
                  · {journalPreview.entry_number} · {journalPreview.date} ·{" "}
                  {journalPreview.currency} {journalPreview.total_debit} ·{" "}
                  {journalPreview.line_count} lines
                  {journalPreview.source && ` · ${journalPreview.source}`}
                </Alert>
              )}
              {journalPreview && !journalPreview.restored && (
                <Button
                  disabled={busy || reason.trim().length < 8}
                  onClick={() => void recoverJournal(true)}
                >
                  Confirm journal draft recovery
                </Button>
              )}
            </Stack>
          )}
          {canRestore && businessScope && (
            <Stack spacing={1}>
              <Typography variant="h6">Recover paid invoices and receipts</Typography>
              <Typography>
                Paid invoice recovery verifies the original settlement.
                Receipts require the original approved order and any posted
                stock movements.
              </Typography>
              <TextField
                select
                label="Workflow record type"
                value={workflowKind}
                disabled={busy}
                onChange={(event) => {
                  setWorkflowKind(event.target.value);
                  setWorkflowPreview(undefined);
                }}
              >
                <MenuItem value="paid_invoice">Paid supplier invoice</MenuItem>
                <MenuItem value="goods_receipt">Accepted receipt</MenuItem>
              </TextField>
              <TextField
                label="Workflow record ID"
                value={workflowId}
                disabled={busy}
                onChange={(event) => {
                  setWorkflowId(event.target.value);
                  setWorkflowPreview(undefined);
                }}
              />
              <Button
                disabled={busy || !workflowId.trim() || reason.trim().length < 8}
                onClick={() => void recoverWorkflowRecord(false)}
              >
                Preview workflow record recovery
              </Button>
              {workflowPreview && (
                <Alert severity={workflowPreview.restored ? "success" : "info"}>
                  {workflowPreview.restored ? "Restored" : "Ready to restore"} ·{" "}
                  {workflowPreview.number} · {workflowPreview.line_count} lines
                  {workflowPreview.total && ` · Total ${workflowPreview.total}`}
                  {workflowPreview.allocation_count !== undefined &&
                    ` · ${workflowPreview.allocation_count} payment allocations`}
                  {Boolean(workflowPreview.payment_count) &&
                    ` · ${workflowPreview.payment_count} historical payments to restore`}
                  {workflowPreview.existing_stock_movement_count !== undefined &&
                    ` · ${workflowPreview.existing_stock_movement_count} existing stock movements`}
                </Alert>
              )}
              {workflowPreview && !workflowPreview.restored && (
                <Button
                  disabled={busy || reason.trim().length < 8}
                  onClick={() => void recoverWorkflowRecord(true)}
                >
                  Confirm workflow record recovery
                </Button>
              )}
            </Stack>
          )}
          {canRestore && businessScope && (
            <Stack spacing={1}>
              <Typography variant="h6">
                Recover selected tenant records
              </Typography>
              <Typography>
                Use record IDs from the snapshot. You can include missing
                companies and branches in the same restore as their dependent
                records. Vendors return unapproved and orders return as drafts.
              </Typography>
              <TextField
                label="Company IDs to restore"
                value={companyIds}
                multiline
                disabled={busy}
                onChange={(event) => {
                  setCompanyIds(event.target.value);
                  setBusinessPreview(undefined);
                }}
              />
              <TextField
                label="Branch IDs to restore"
                value={branchIds}
                multiline
                disabled={busy}
                onChange={(event) => {
                  setBranchIds(event.target.value);
                  setBusinessPreview(undefined);
                }}
              />
              <TextField
                label="Vendor IDs to restore"
                value={vendorIds}
                multiline
                disabled={busy}
                onChange={(event) => {
                  setVendorIds(event.target.value);
                  setBusinessPreview(undefined);
                }}
              />
              <TextField
                label="Draft purchase order IDs to restore"
                value={orderIds}
                multiline
                disabled={busy}
                onChange={(event) => {
                  setOrderIds(event.target.value);
                  setBusinessPreview(undefined);
                }}
              />
              <TextField
                label="Document IDs to restore"
                value={documentIds}
                multiline
                disabled={busy}
                onChange={(event) => {
                  setDocumentIds(event.target.value);
                  setBusinessPreview(undefined);
                }}
              />
              <Button
                disabled={
                  busy ||
                  (!companyIds.trim() &&
                    !branchIds.trim() &&
                    !vendorIds.trim() &&
                    !orderIds.trim() &&
                    !documentIds.trim()) ||
                  reason.trim().length < 8
                }
                onClick={() => void restoreBusiness(false)}
              >
                Preview selected business records
              </Button>
              {businessPreview && (
                <Alert severity={businessPreview.restored ? "success" : "info"}>
                  {businessPreview.restored ? "Restored" : "Ready to restore"} ·{" "}
                  {businessPreview.vendor_count} vendors ·{" "}
                  {businessPreview.purchase_order_count} drafts ·{" "}
                  {businessPreview.line_count} order lines ·{" "}
                  {businessPreview.document_count} documents ·{" "}
                  {businessPreview.company_count ?? 0} companies ·{" "}
                  {businessPreview.branch_count ?? 0} branches
                  {businessPreview.default_branch_id &&
                    ` · Default branch ${businessPreview.default_branch_id}`}
                </Alert>
              )}
              {businessPreview && !businessPreview.restored && (
                <Button
                  disabled={busy || reason.trim().length < 8}
                  onClick={() => void restoreBusiness(true)}
                >
                  Confirm selected business restore
                </Button>
              )}
            </Stack>
          )}
          {canRestore && (
            <>
              <TextField
                label="Source company ID from snapshot"
                value={source}
                onChange={(event) => {
                  setSource(event.target.value);
                  setPreview(undefined);
                }}
                disabled={busy}
              />
              <TextField
                label="Target company ID in this tenant"
                value={target}
                onChange={(event) => {
                  setTarget(event.target.value);
                  setPreview(undefined);
                }}
                disabled={busy}
              />
              <FormControlLabel
                label="Restore company chart"
                control={
                  <Checkbox
                    checked={chart}
                    onChange={(_, value) => {
                      setChart(value);
                      setPreview(undefined);
                    }}
                    disabled={busy}
                  />
                }
              />
              <FormControlLabel
                label="Restore fiscal calendar"
                control={
                  <Checkbox
                    checked={calendar}
                    onChange={(_, value) => {
                      setCalendar(value);
                      setPreview(undefined);
                    }}
                    disabled={busy}
                  />
                }
              />
              <Button
                disabled={
                  busy ||
                  !source ||
                  !target ||
                  (!chart && !calendar) ||
                  reason.trim().length < 8
                }
                onClick={() => void restore(false)}
              >
                Preview setup restore
              </Button>
              {preview && (
                <Alert severity={preview.restored ? "success" : "info"}>
                  {preview.restored ? "Restored" : "Ready to restore"} ·{" "}
                  {preview.account_count} accounts · {preview.period_count}{" "}
                  periods
                  {preview.preserves_record_ids && " · Original record IDs"}
                </Alert>
              )}
              {preview && !preview.restored && (
                <Button
                  disabled={busy || reason.trim().length < 8}
                  onClick={() => void restore(true)}
                >
                  Confirm setup restore
                </Button>
              )}
            </>
          )}
        </>
      )}
    </Stack>
  );
}
