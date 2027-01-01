"use client";
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  MenuItem,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
export function PlatformSLASettings() {
  const [policies, setPolicies] = useState<
    { priority: string; response_minutes: number; resolution_minutes: number }[]
  >([]);
  const [priority, setPriority] = useState("NORMAL"),
    [responseMinutes, setResponseMinutes] = useState(60),
    [resolutionMinutes, setResolutionMinutes] = useState(240);
  const [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [revision, setRevision] = useState(0),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    apiFetch("/platform/support-slas", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        if (!response.ok)
          throw new Error("Support SLA policies could not be loaded.");
        return response.json();
      })
      .then((data) => {
        if (!controller.signal.aborted) setPolicies(data);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [revision]);
  async function save() {
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch("/platform/support-slas", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          priority,
          response_minutes: responseMinutes,
          resolution_minutes: resolutionMinutes,
          reason,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
      setRevision((value) => value + 1);
      setReason("");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Paper sx={{ p: 3 }}>
      <Stack spacing={2}>
        <Typography variant="h6">Support SLA policies</Typography>
        <Typography variant="body2">
          Changes apply to new tickets. Existing response and resolution
          deadlines are preserved.
        </Typography>
        {policies.map((policy) => (
          <Typography key={policy.priority}>
            {policy.priority}: response {policy.response_minutes} minutes ·
            resolution {policy.resolution_minutes} minutes
          </Typography>
        ))}
        {!policies.length && (
          <Typography>No SLA policies configured.</Typography>
        )}
        {error && <Alert severity="error">{error}</Alert>}
        <TextField
          select
          label="SLA priority"
          value={priority}
          onChange={(event) => setPriority(event.target.value)}
        >
          {["NORMAL", "HIGH", "CRITICAL"].map((value) => (
            <MenuItem key={value} value={value}>
              {value}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          label="First response minutes"
          type="number"
          value={responseMinutes}
          onChange={(event) => setResponseMinutes(Number(event.target.value))}
        />
        <TextField
          label="Resolution minutes"
          type="number"
          value={resolutionMinutes}
          onChange={(event) => setResolutionMinutes(Number(event.target.value))}
        />
        <TextField
          label="SLA policy justification"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
        <Button
          disabled={
            busy ||
            reason.trim().length < 8 ||
            responseMinutes < 1 ||
            resolutionMinutes < responseMinutes
          }
          onClick={() => void save()}
        >
          Confirm SLA policy
        </Button>
      </Stack>
    </Paper>
  );
}
