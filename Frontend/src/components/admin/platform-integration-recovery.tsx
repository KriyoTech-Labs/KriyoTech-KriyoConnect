"use client";
import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
type FailedRun = {
  id: string;
  tenant_id: string;
  organization: string;
  resource: string;
  status: string;
};
type Uncertain = {
  id: string;
  organization: string;
  resource: string;
  status: string;
  updated_at: string;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformIntegrationRecovery({
  organization,
  runs,
  onChanged,
}: {
  organization: string;
  runs: FailedRun[];
  onChanged: () => void;
}) {
  const identity = usePlatformIdentity(),
    canManage = !!identity?.capabilities.includes("integrations.manage");
  const [uncertain, setUncertain] = useState<Uncertain[]>([]),
    [page, setPage] = useState(1),
    [count, setCount] = useState(0),
    [selected, setSelected] = useState<FailedRun | null>(null),
    [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false);
  const operation = useRef({ fingerprint: "", key: "" });
  useEffect(() => {
    const controller = new AbortController();
    apiFetch(
      `/platform/integration-uncertain-writes?page=${page}${organization ? `&tenant_id=${encodeURIComponent(organization)}` : ""}`,
      { signal: controller.signal, cache: "no-store" },
    )
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) {
          setUncertain(data.results);
          setCount(data.count);
        }
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [organization, page]);
  async function retry() {
    if (!selected) return;
    setBusy(true);
    setError("");
    const fingerprint = JSON.stringify({ id: selected.id, reason });
    if (operation.current.fingerprint !== fingerprint)
      operation.current = { fingerprint, key: crypto.randomUUID() };
    try {
      const result = await read(
        await apiFetch(
          `/platform/organizations/${selected.tenant_id}/integration-sync-runs/${selected.id}/retry`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              request_key: operation.current.key,
              confirm: true,
              reason,
            }),
          },
        ),
      );
      setNotice(
        `Inbound import attempt ${result.run_id} is recorded. Review its current status in synchronization history.`,
      );
      setSelected(null);
      onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Stack spacing={2}>
      <Typography variant="h5">Integration recovery</Typography>
      {error && !selected && <Alert severity="error">{error}</Alert>}
      {notice && <Alert severity="info">{notice}</Alert>}
      {canManage &&
        runs
          .filter((run) => run.status === "FAILED")
          .map((run) => (
            <Paper key={run.id} sx={{ p: 2 }}>
              <Typography>
                {run.organization} · {run.resource}: Failed inbound run
              </Typography>
              <Button
                onClick={() => {
                  setSelected(run);
                  setReason("");
                  setError("");
                  operation.current = { fingerprint: "", key: "" };
                }}
              >
                Review inbound retry
              </Button>
            </Paper>
          ))}
      <Typography>Uncertain outbound records</Typography>
      <Alert severity="warning">
        These writes may have reached the external ERP. Automatic replay is
        disabled. The organization must reconcile the remote document reference
        through its existing ERP review workflow.
      </Alert>
      {uncertain.map((row) => (
        <Paper key={row.id} sx={{ p: 2 }}>
          <Typography>
            {row.organization} · {row.resource}: {row.status} · {row.updated_at}
          </Typography>
        </Paper>
      ))}
      {!uncertain.length && (
        <Typography>No uncertain outbound records in this scope.</Typography>
      )}
      <Stack direction="row">
        <Button
          disabled={page === 1}
          onClick={() => setPage((value) => value - 1)}
        >
          Previous uncertain records
        </Button>
        <Button
          disabled={page * 25 >= count}
          onClick={() => setPage((value) => value + 1)}
        >
          Next uncertain records
        </Button>
      </Stack>
      <Dialog
        open={!!selected}
        onClose={() => {
          if (!busy) setSelected(null);
        }}
      >
        <DialogTitle>Confirm inbound import retry</DialogTitle>
        <DialogContent>
          <Stack spacing={2}>
            {error && <Alert severity="error">{error}</Alert>}
            <Alert severity="warning">
              This repeats an inbound read under the original integration
              owner&apos;s current permissions. Existing record identifiers protect
              against duplicate imports. Outbound accounting writes cannot be
              retried here.
            </Alert>
            <TextField
              label="Integration retry justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setSelected(null)}>
            Cancel
          </Button>
          <Button
            disabled={busy || reason.trim().length < 8}
            onClick={() => void retry()}
          >
            Confirm inbound retry
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
