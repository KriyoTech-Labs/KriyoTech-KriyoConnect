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
  Stack,
  Switch,
  TextField,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
type Rollout = {
  enabled: boolean;
  rollout_percentage: number;
  target_plans: string[];
  target_companies: string[];
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformRollout({
  application,
  canManage,
}: {
  application: string;
  canManage: boolean;
}) {
  const [open, setOpen] = useState(false),
    [value, setValue] = useState<Rollout | null>(null),
    [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function load() {
    setOpen(true);
    setBusy(true);
    setError("");
    setReason("");
    setValue(null);
    try {
      setValue(
        await read(
          await apiFetch(`/platform/applications/${application}/rollout`, {
            cache: "no-store",
          }),
        ),
      );
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      await read(
        await apiFetch(`/platform/applications/${application}/rollout`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...value, reason }),
        }),
      );
      setOpen(false);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Button onClick={() => void load()}>Rollout</Button>
      <Dialog
        open={open}
        onClose={() => {
          if (!busy) setOpen(false);
        }}
        fullWidth
      >
        <DialogTitle>Rollout: {application}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            <Alert severity="warning">
              This global gate restricts existing entitlements immediately.
              Targets are combined; empty lists include all. Percentage uses
              stable organization buckets. Enabling this gate does not grant a
              license.
            </Alert>
            {error && <Alert severity="error">{error}</Alert>}
            {value && (
              <>
                <FormControlLabel
                  label="Release gate enabled"
                  control={
                    <Switch
                      checked={value.enabled}
                      disabled={!canManage || busy}
                      onChange={(event) =>
                        setValue({ ...value, enabled: event.target.checked })
                      }
                    />
                  }
                />
                <TextField
                  label="Rollout percentage"
                  type="number"
                  slotProps={{ htmlInput: { min: 0, max: 100 } }}
                  value={value.rollout_percentage}
                  disabled={!canManage || busy}
                  onChange={(event) =>
                    setValue({
                      ...value,
                      rollout_percentage: Number(event.target.value),
                    })
                  }
                />
                <TextField
                  label="Plan slugs (comma separated)"
                  value={value.target_plans.join(",")}
                  disabled={!canManage || busy}
                  onChange={(event) =>
                    setValue({
                      ...value,
                      target_plans: event.target.value
                        ? event.target.value.split(",")
                        : [],
                    })
                  }
                />
                <TextField
                  label="Organization UUIDs (comma separated)"
                  value={value.target_companies.join(",")}
                  disabled={!canManage || busy}
                  onChange={(event) =>
                    setValue({
                      ...value,
                      target_companies: event.target.value
                        ? event.target.value.split(",")
                        : [],
                    })
                  }
                />
                {canManage && (
                  <TextField
                    label="Rollout justification"
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    disabled={busy}
                  />
                )}
              </>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setOpen(false)}>
            Close
          </Button>
          {canManage && (
            <Button
              disabled={busy || !value || reason.trim().length < 8}
              onClick={() => void save()}
            >
              Confirm global rollout
            </Button>
          )}
        </DialogActions>
      </Dialog>
    </>
  );
}
