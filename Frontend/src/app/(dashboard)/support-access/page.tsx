"use client";

import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Paper,
  Skeleton,
  Stack,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";

type Session = {
  id: string;
  organization: string;
  requested_by: string;
  justification: string;
  status: string;
  expires_at: string;
};
export default function SupportConsentPage() {
  const [rows, setRows] = useState<Session[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [saving, setSaving] = useState(false);
  const [revision, setRevision] = useState(0);
  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [decision, setDecision] = useState<{
    session: Session;
    approve: boolean;
  } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    setBusy(true);
    setError("");
    apiFetch(`/support-access/consent?page=${page}`, {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        if (!response.ok)
          throw new Error(
            "Only the active workspace owner can manage support approvals.",
          );
        return response.json();
      })
      .then((data) => {
        if (!controller.signal.aborted) {
          setRows(data.results);
          setCount(data.count);
        }
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [revision, page]);
  async function confirm() {
    if (!decision) return;
    setSaving(true);
    setError("");
    try {
      const response = await apiFetch("/support-access/consent", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: decision.session.id,
          approve: decision.approve,
        }),
      });
      const data = await response.json();
      if (!response.ok)
        throw new Error(
          data.detail || "Support approval could not be updated.",
        );
      setDecision(null);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Customer support approvals</Typography>
      <Alert severity="info">
        You control access to this workspace. Approval allows the requesting
        platform staff member to see a read-only operational summary until the
        displayed expiry. Business documents and credentials are not included.
      </Alert>
      {error && (
        <Alert
          severity="error"
          action={
            <Button onClick={() => setRevision((value) => value + 1)}>
              Retry
            </Button>
          }
        >
          {error}
        </Alert>
      )}
      {busy ? (
        <Skeleton height={200} />
      ) : (
        !error && (
          <>
            {!rows.length && (
              <Typography>No support requests for this workspace.</Typography>
            )}
            {rows.map((session) => (
              <Paper key={session.id} sx={{ p: 3 }}>
                <Stack spacing={1}>
                  <Typography variant="h6">{session.organization}</Typography>
                  <Typography>Requested by {session.requested_by}</Typography>
                  <Typography>{session.justification}</Typography>
                  <Typography variant="body2">
                    {session.status} · Expires{" "}
                    {new Date(session.expires_at).toLocaleString()}
                  </Typography>
                  <Stack direction="row" sx={{ gap: 1 }}>
                    {session.status === "PENDING" && (
                      <Button
                        onClick={() => setDecision({ session, approve: true })}
                      >
                        Review approval
                      </Button>
                    )}
                    {["PENDING", "APPROVED"].includes(session.status) && (
                      <Button
                        color="error"
                        onClick={() => setDecision({ session, approve: false })}
                      >
                        Revoke access
                      </Button>
                    )}
                  </Stack>
                </Stack>
              </Paper>
            ))}
            <Stack direction="row">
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
          </>
        )
      )}
      <Dialog
        open={!!decision}
        onClose={() => {
          if (!saving) setDecision(null);
        }}
      >
        <DialogTitle>
          {decision?.approve
            ? "Approve limited support access?"
            : "Revoke support access?"}
        </DialogTitle>
        <DialogContent>
          <Typography>{decision?.session.justification}</Typography>
          <Typography sx={{ mt: 2 }}>
            Expires {decision?.session.expires_at}. You can revoke approval at
            any time.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button disabled={saving} onClick={() => setDecision(null)}>
            Cancel
          </Button>
          <Button disabled={saving} onClick={() => void confirm()}>
            Confirm
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
