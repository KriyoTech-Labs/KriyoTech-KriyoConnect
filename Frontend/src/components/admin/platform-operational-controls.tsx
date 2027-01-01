"use client";
import { useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
export function PlatformOperationalControls({
  resource,
  row,
  onChanged,
}: {
  resource: string;
  row: Record<string, unknown>;
  onChanged: () => void;
}) {
  const identity = usePlatformIdentity();
  const account = resource === "users";
  const [accountAction, setAccountAction] = useState("revoke_sessions");
  const notification = resource === "announcements";
  const allowed = identity?.capabilities.includes(
    notification
      ? "notifications.manage"
      : account
        ? "users.manage"
        : "automation.manage",
  );
  const [open, setOpen] = useState(false),
    [busy, setBusy] = useState(false),
    [reason, setReason] = useState(""),
    [error, setError] = useState("");
  const [enabled, setEnabled] = useState(
    Boolean(resource === "automation" ? row.enabled : row.active),
  );
  const [approval, setApproval] = useState(Boolean(row.human_approval));
  async function confirm() {
    setBusy(true);
    setError("");
    try {
      const path = notification
        ? `/platform/announcements/${row.id}/deliveries`
        : `/platform/${resource}`;
      const payload = notification
        ? { reason }
        : account
          ? { user_id: row.id, action: accountAction, reason }
          : resource === "automation"
            ? { task_id: row.id, enabled, reason }
            : {
                agent_id: row.id,
                active: enabled,
                human_approval: approval,
                reason,
              };
      const response = await apiFetch(path, {
        method: notification ? "POST" : "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
      setOpen(false);
      setReason("");
      onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!allowed) return null;
  return (
    <>
      <Button
        disabled={
          (notification && !!row.delivery_completed_at) ||
          (account && (!!row.platform_staff || row.email === identity?.email))
        }
        onClick={() => {
          setError("");
          setOpen(true);
        }}
      >
        {notification
          ? "Deliver next batch"
          : account
            ? "Manage account"
            : "Change policy"}
      </Button>
      <Dialog
        open={open}
        onClose={() => {
          if (!busy) setOpen(false);
        }}
        fullWidth
        maxWidth="sm"
      >
        <DialogTitle>
          {notification
            ? "Confirm in-app notification delivery"
            : "Change operational policy"}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {notification ? (
              <Typography>
                Deliver the next bounded batch to the targeted audience.
                Preferences and publication dates apply; retries do not
                duplicate delivery.
              </Typography>
            ) : account ? (
              <>
                <Typography>
                  {String(row.email)} · Changes affect all organization
                  memberships.
                </Typography>
                <TextField
                  select
                  label="Account action"
                  value={accountAction}
                  onChange={(event) => setAccountAction(event.target.value)}
                >
                  {["activate", "suspend", "revoke_sessions"].map((value) => (
                    <MenuItem key={value} value={value}>
                      {value.replaceAll("_", " ")}
                    </MenuItem>
                  ))}
                </TextField>
              </>
            ) : (
              <>
                <Typography>{String(row.name || "Scheduled task")}</Typography>
                <FormControlLabel
                  control={
                    <Switch
                      checked={enabled}
                      onChange={(event) => setEnabled(event.target.checked)}
                    />
                  }
                  label="Enabled"
                />
                {resource === "ai-agents" && (
                  <FormControlLabel
                    control={
                      <Switch
                        checked={approval}
                        onChange={(event) => setApproval(event.target.checked)}
                      />
                    }
                    label="Require human approval"
                  />
                )}
              </>
            )}
            <TextField
              label="Operational change justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button
            disabled={busy || reason.trim().length < 8}
            onClick={() => void confirm()}
          >
            Confirm policy
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
