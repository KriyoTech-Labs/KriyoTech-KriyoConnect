"use client";
import { useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Stack,
  TextField,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
export function PlatformAnnouncementComposer({
  onCreated,
}: {
  onCreated: () => void;
}) {
  const [open, setOpen] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [title, setTitle] = useState(""),
    [body, setBody] = useState(""),
    [audience, setAudience] = useState("ALL"),
    [priority, setPriority] = useState("INFO");
  const [targets, setTargets] = useState(""),
    [industries, setIndustries] = useState(""),
    [applications, setApplications] = useState("");
  const [publishAt, setPublishAt] = useState(""),
    [reason, setReason] = useState("");
  function list(value: string) {
    return value
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      const payload = {
        title,
        body,
        audience,
        priority,
        target_plans: audience === "SPECIFIC_PLANS" ? list(targets) : [],
        target_tenant_ids: audience === "SPECIFIC_TENANTS" ? list(targets) : [],
        target_industries: list(industries),
        target_applications: list(applications),
        publish_at: publishAt ? new Date(publishAt).toISOString() : undefined,
        reason,
      };
      const response = await apiFetch("/platform/announcements", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
      setOpen(false);
      onCreated();
      setTitle("");
      setBody("");
      setReason("");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Button
        variant="contained"
        onClick={() => {
          setOpen(true);
          setError("");
        }}
      >
        Schedule announcement
      </Button>
      <Dialog
        open={open}
        onClose={() => {
          if (!busy) setOpen(false);
        }}
        fullWidth
        maxWidth="md"
      >
        <DialogTitle>Schedule platform announcement</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            <Alert severity="info">
              The existing inbox delivers in bounded batches, honoring
              announcement preferences. Leaving publication time empty schedules
              the next worker pass.
            </Alert>
            {error && <Alert severity="error">{error}</Alert>}
            <TextField
              label="Announcement title"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
            />
            <TextField
              label="Announcement message"
              multiline
              minRows={4}
              value={body}
              onChange={(event) => setBody(event.target.value)}
            />
            <TextField
              select
              label="Audience"
              value={audience}
              onChange={(event) => setAudience(event.target.value)}
            >
              {[
                "ALL",
                "ACTIVE",
                "TRIAL",
                "PAST_DUE",
                "SPECIFIC_PLANS",
                "SPECIFIC_TENANTS",
              ].map((value) => (
                <MenuItem key={value} value={value}>
                  {value.replaceAll("_", " ")}
                </MenuItem>
              ))}
            </TextField>
            <TextField
              select
              label="Priority"
              value={priority}
              onChange={(event) => setPriority(event.target.value)}
            >
              {["INFO", "WARNING", "CRITICAL", "MAINTENANCE"].map((value) => (
                <MenuItem key={value} value={value}>
                  {value}
                </MenuItem>
              ))}
            </TextField>
            {audience.startsWith("SPECIFIC") && (
              <TextField
                label="Target plan slugs or organization IDs (comma separated)"
                value={targets}
                onChange={(event) => setTargets(event.target.value)}
              />
            )}
            <TextField
              label="Industry filters (comma separated)"
              value={industries}
              onChange={(event) => setIndustries(event.target.value)}
            />
            <TextField
              label="Required enabled application identifiers (comma separated)"
              value={applications}
              onChange={(event) => setApplications(event.target.value)}
            />
            <TextField
              label="Publication time"
              type="datetime-local"
              slotProps={{ inputLabel: { shrink: true } }}
              value={publishAt}
              onChange={(event) => setPublishAt(event.target.value)}
            />
            <TextField
              label="Announcement justification"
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
            disabled={busy || !title || !body || reason.trim().length < 8}
            onClick={() => void save()}
          >
            Confirm announcement schedule
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
