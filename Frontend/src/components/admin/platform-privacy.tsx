"use client";
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";

type Case = {
  id: string;
  tenant_id: string;
  request_type: string;
  status: string;
  revision: number;
  due_at: string;
  overdue: boolean;
  legal_hold: boolean;
  identity_verified: boolean;
  subject_user_id?: string | null;
  completion_evidence_recorded: boolean;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformPrivacy({
  organization = "",
}: {
  organization?: string;
}) {
  const identity = usePlatformIdentity();
  const canRead = !!identity?.capabilities.includes("privacy.read"),
    canManage = !!identity?.capabilities.includes("privacy.manage");
  const [rows, setRows] = useState<Case[]>([]),
    [count, setCount] = useState(0),
    [page, setPage] = useState(1),
    [reload, setReload] = useState(0);
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [creating, setCreating] = useState(false),
    [selected, setSelected] = useState<Case | null>(null);
  const [tenant, setTenant] = useState(organization),
    [kind, setKind] = useState("ACCESS"),
    [deadline, setDeadline] = useState(""),
    [categories, setCategories] = useState("profile"),
    [reason, setReason] = useState("");
  const [status, setStatus] = useState("IN_PROGRESS"),
    [proof, setProof] = useState(""),
    [evidence, setEvidence] = useState(""),
    [key, setKey] = useState("");
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    apiFetch(
      `/platform/privacy-requests?page=${page}&tenant_id=${encodeURIComponent(organization)}`,
      { cache: "no-store", signal: controller.signal },
    )
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) {
          setRows(data.results);
          setCount(data.count);
        }
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(cause.message);
      });
    return () => controller.abort();
  }, [canRead, organization, page, reload]);
  function open(row: Case | null) {
    setSelected(row);
    setCreating(!row);
    setReason("");
    setProof("");
    setEvidence("");
    setDeadline("");
    setError("");
    setStatus("IN_PROGRESS");
    setTenant(organization);
    setKey(crypto.randomUUID());
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      const payload = creating
        ? {
            tenant_id: tenant,
            request_key: key,
            request_type: kind,
            due_at: new Date(deadline).toISOString(),
            data_categories: categories
              .split(",")
              .map((value) => value.trim())
              .filter(Boolean),
            reason,
            confirm: true,
          }
        : {
            revision: selected!.revision,
            status,
            identity_reference: proof || undefined,
            completion_evidence: evidence || undefined,
            reason,
            confirm: true,
          };
      await read(
        await apiFetch(
          creating
            ? "/platform/privacy-requests"
            : `/platform/privacy-requests/${selected!.id}`,
          {
            method: creating ? "POST" : "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          },
        ),
      );
      setCreating(false);
      setSelected(null);
      setReload((value) => value + 1);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">Privacy read permission is required.</Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Privacy requests</Typography>
      <Alert severity="info">
        Track reviewed requests and evidence references. Deadlines are set by
        the reviewer. Completion records work performed through an approved
        process; this screen does not erase data or generate a subject-data
        export.
      </Alert>
      {error && !creating && !selected && (
        <Alert severity="error">{error}</Alert>
      )}
      {canManage && (
        <Button onClick={() => open(null)}>Register privacy request</Button>
      )}
      <Button
        onClick={() => {
          setError("");
          setReload((value) => value + 1);
        }}
      >
        Reload privacy cases
      </Button>
      {rows.map((row) => (
        <Paper key={row.id} sx={{ p: 2 }}>
          <Stack spacing={1}>
            <Typography>
              {row.request_type} · {row.status} · Organization {row.tenant_id}
            </Typography>
            {row.subject_user_id && (
              <Typography>Customer subject ID {row.subject_user_id}</Typography>
            )}
            <Typography>
              Due {row.due_at}
              {row.overdue ? " · OVERDUE" : ""} · Identity{" "}
              {row.identity_verified ? "reviewed" : "pending"} · Revision{" "}
              {row.revision}
            </Typography>
            {row.legal_hold && (
              <Alert severity="warning">
                Legal hold applies. Deletion fulfillment is blocked.
              </Alert>
            )}
            {canManage && ["PENDING", "IN_PROGRESS"].includes(row.status) && (
              <Button onClick={() => open(row)}>Review privacy case</Button>
            )}
          </Stack>
        </Paper>
      ))}
      {!rows.length && <Typography>No privacy cases found.</Typography>}
      <Stack direction="row">
        <Typography>
          {count} cases · Page {page}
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
        open={creating || !!selected}
        onClose={() => {
          if (!busy) {
            setCreating(false);
            setSelected(null);
          }
        }}
        fullWidth
        maxWidth="sm"
      >
        <DialogTitle>
          {creating ? "Register privacy request" : "Review privacy case"}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {creating ? (
              <>
                <TextField
                  label="Privacy organization ID"
                  value={tenant}
                  onChange={(event) => setTenant(event.target.value)}
                />
                <TextField
                  select
                  label="Request type"
                  value={kind}
                  onChange={(event) => setKind(event.target.value)}
                >
                  {[
                    "ACCESS",
                    "DELETION",
                    "PORTABILITY",
                    "RECTIFICATION",
                    "RESTRICTION",
                    "OBJECTION",
                  ].map((value) => (
                    <MenuItem key={value} value={value}>
                      {value}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField
                  label="Reviewed deadline"
                  type="datetime-local"
                  value={deadline}
                  onChange={(event) => setDeadline(event.target.value)}
                  slotProps={{ inputLabel: { shrink: true } }}
                />
                <TextField
                  label="Data categories (comma separated)"
                  value={categories}
                  onChange={(event) => setCategories(event.target.value)}
                />
              </>
            ) : (
              <>
                <TextField
                  select
                  label="Privacy decision"
                  value={status}
                  onChange={(event) => setStatus(event.target.value)}
                >
                  {(selected?.status === "PENDING"
                    ? ["IN_PROGRESS", "REJECTED", "CANCELLED"]
                    : ["IN_PROGRESS", "COMPLETED", "REJECTED", "CANCELLED"]
                  ).map((value) => (
                    <MenuItem key={value} value={value}>
                      {value}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField
                  label="Reviewed identity evidence reference"
                  value={proof}
                  onChange={(event) => setProof(event.target.value)}
                  helperText={
                    selected?.identity_verified
                      ? "Existing identity evidence is retained when blank."
                      : "Use a secure case reference; do not paste identity documents."
                  }
                />
                <TextField
                  label="Response or fulfillment evidence reference"
                  value={evidence}
                  onChange={(event) => setEvidence(event.target.value)}
                />
              </>
            )}
            <TextField
              label="Privacy decision justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button
            disabled={busy}
            onClick={() => {
              setCreating(false);
              setSelected(null);
            }}
          >
            Cancel
          </Button>
          <Button
            disabled={
              busy ||
              reason.trim().length < 8 ||
              (creating && (!tenant || !deadline || !categories))
            }
            onClick={() => void save()}
          >
            Confirm reviewed privacy action
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
