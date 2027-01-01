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
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
type Template = {
  key: string;
  title: string;
  body: string;
  enabled: boolean;
  updated_at: string | null;
  channel: string;
};
type Delivery = {
  id: string;
  tenant_id: string;
  status: string;
  template: string;
  created_at: string;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformNotificationTemplates() {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("notifications.read"),
    canManage = !!identity?.capabilities.includes("notifications.manage");
  const [rows, setRows] = useState<Template[]>([]),
    [deliveries, setDeliveries] = useState<Delivery[]>([]),
    [count, setCount] = useState(0),
    [page, setPage] = useState(1),
    [reload, setReload] = useState(0);
  const [selected, setSelected] = useState<Template | null>(null),
    [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    Promise.all([
      apiFetch("/platform/notification-templates", {
        cache: "no-store",
        signal: controller.signal,
      }).then(read),
      apiFetch(`/platform/notification-deliveries?page=${page}`, {
        cache: "no-store",
        signal: controller.signal,
      }).then(read),
    ])
      .then(([templates, history]) => {
        if (!controller.signal.aborted) {
          setRows(templates);
          setDeliveries(history.results);
          setCount(history.count);
        }
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(cause.message);
      });
    return () => controller.abort();
  }, [canRead, page, reload]);
  async function save() {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      await read(
        await apiFetch("/platform/notification-templates", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            key: selected.key,
            title: selected.title,
            body: selected.body,
            enabled: selected.enabled,
            expected_updated_at: selected.updated_at,
            confirm: true,
            reason,
          }),
        }),
      );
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
      <Alert severity="warning">
        Notification read permission is required.
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Lifecycle notification templates</Typography>
      <Alert severity="info">
        Reviewed in-app notices for unrestricted customer owners. Trial notices
        start three days before expiry; subscription notices start seven days
        before period end. Onboarding notices cover new subscriptions from the
        last seven days. Each event is delivered once per owner, respecting
        subscription lifecycle preferences. Email delivery is not configured by
        this screen.
      </Alert>
      {error && !selected && <Alert severity="error">{error}</Alert>}
      <Button
        onClick={() => {
          setError("");
          setReload((value) => value + 1);
        }}
      >
        Reload templates and delivery history
      </Button>
      {rows.map((row) => (
        <Paper key={row.key} sx={{ p: 2 }}>
          <Typography variant="h6">
            {row.key} · {row.enabled ? "Enabled" : "Disabled"}
          </Typography>
          <Typography>{row.title}</Typography>
          <Typography sx={{ whiteSpace: "pre-wrap" }}>{row.body}</Typography>
          {canManage && (
            <Button
              onClick={() => {
                setSelected(row);
                setReason("");
                setError("");
              }}
            >
              Review {row.key} template
            </Button>
          )}
        </Paper>
      ))}
      <Typography variant="h5">Delivery history</Typography>
      {deliveries.map((row) => (
        <Typography key={row.id}>
          {row.created_at} · {row.template} · {row.status} · Organization{" "}
          {row.tenant_id}
        </Typography>
      ))}
      {!deliveries.length && (
        <Typography>No lifecycle deliveries recorded.</Typography>
      )}
      <Stack direction="row">
        <Typography>
          {count} records · Page {page}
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
        fullWidth
        maxWidth="md"
        onClose={() => {
          if (!busy) setSelected(null);
        }}
      >
        <DialogTitle>Review lifecycle template</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            <Alert severity="info">
              Allowed substitutions:{" "}
              {"${organization}, ${deadline}, ${workspace}"}. Templates are
              plain text. Enabling can notify eligible owners on the next
              scheduled worker run.
            </Alert>
            <TextField
              label="Lifecycle notice title"
              value={selected?.title || ""}
              onChange={(event) =>
                setSelected(
                  (row) => row && { ...row, title: event.target.value },
                )
              }
            />
            <TextField
              label="Lifecycle notice body"
              multiline
              minRows={4}
              value={selected?.body || ""}
              onChange={(event) =>
                setSelected(
                  (row) => row && { ...row, body: event.target.value },
                )
              }
            />
            <FormControlLabel
              label="Enable scheduled lifecycle notice"
              control={
                <Switch
                  checked={selected?.enabled || false}
                  onChange={(_, value) =>
                    setSelected((row) => row && { ...row, enabled: value })
                  }
                />
              }
            />
            <TextField
              label="Template review justification"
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
            disabled={
              busy ||
              reason.trim().length < 8 ||
              !selected?.title.trim() ||
              !selected.body.trim()
            }
            onClick={() => void save()}
          >
            Confirm reviewed notification template
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
