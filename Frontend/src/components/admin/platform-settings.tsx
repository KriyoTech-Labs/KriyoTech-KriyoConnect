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
  MenuItem,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
export function PlatformSettings() {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("settings.read"),
    canManage = !!identity?.capabilities.includes("settings.manage");
  const [observedIp, setObservedIp] = useState("");
  const [settings, setSettings] = useState<
      Record<string, string | boolean | number | string[]>
    >({}),
    [key, setKey] = useState("");
  const [value, setValue] = useState<string | boolean | number | string[]>(""),
    [reason, setReason] = useState(""),
    [error, setError] = useState("");
  const [revision, setRevision] = useState(0),
    [open, setOpen] = useState(false),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    apiFetch("/platform/settings", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        if (!response.ok)
          throw new Error("Platform settings could not be loaded.");
        setObservedIp(response.headers.get("X-Observed-Connection-IP") || "");
        return response.json();
      })
      .then((data) => {
        if (!controller.signal.aborted) setSettings(data);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [canRead, revision]);
  async function save() {
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch("/platform/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key, value, reason }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
      setOpen(false);
      setRevision((value) => value + 1);
      setReason("");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">
        Platform settings read permission is required.
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Platform settings</Typography>
      <Alert severity="info">
        Maintenance restricts customer API writes while preserving sign-in,
        billing, support and platform administration. Global currency and
        timezone defaults apply to newly created legal companies; existing
        overrides are preserved.
      </Alert>
      {error && !open && <Alert severity="error">{error}</Alert>}
      <TextField
        select
        label="Setting"
        value={key}
        onChange={(event) => {
          setKey(event.target.value);
          setValue(settings[event.target.value]);
        }}
      >
        {Object.keys(settings).map((key) => (
          <MenuItem key={key} value={key}>
            {key.replaceAll("_", " ")}
          </MenuItem>
        ))}
      </TextField>
      {observedIp && (
        <Typography>
          Observed connection address: {observedIp}. Behind proxies, enforce
          client IP restrictions at the trusted ingress; forwarded headers are
          not trusted by this control.
        </Typography>
      )}
      {key && (
        <>
          {typeof value === "boolean" ? (
            <FormControlLabel
              control={
                <Switch
                  checked={value}
                  disabled={!canManage}
                  onChange={(event) => setValue(event.target.checked)}
                />
              }
              label={key.replaceAll("_", " ")}
            />
          ) : (
            <TextField
              label="Setting value"
              multiline={Array.isArray(value)}
              type={typeof value === "number" ? "number" : "text"}
              value={Array.isArray(value) ? value.join("\n") : value}
              disabled={!canManage}
              onChange={(event) =>
                setValue(
                  Array.isArray(value)
                    ? event.target.value
                        .split(/[\n,]/)
                        .map((item) => item.trim())
                        .filter(Boolean)
                    : typeof value === "number"
                      ? Number(event.target.value)
                      : event.target.value,
                )
              }
            />
          )}
          <Typography>
            Current value: {String(settings[key]) || "Not configured"}
          </Typography>
          {canManage && (
            <Button onClick={() => setOpen(true)}>Review setting change</Button>
          )}
        </>
      )}
      <Dialog
        open={open}
        onClose={() => {
          if (!busy) setOpen(false);
        }}
        fullWidth
        maxWidth="sm"
      >
        <DialogTitle>Confirm platform setting</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            <Typography>
              {key.replaceAll("_", " ")}: {String(settings[key])} →{" "}
              {String(value)}
            </Typography>
            <TextField
              label="Setting change justification"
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
            onClick={() => void save()}
          >
            Confirm setting change
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
