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
type Version = {
  id: number;
  number: number;
  definition: unknown;
  published_at: string;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.detail || data.error || JSON.stringify(data));
  return data;
}
export function PlatformContracts() {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("billing.read"),
    canManage = !!identity?.capabilities.includes("billing.manage");
  const [plans, setPlans] = useState<{ id: string; name: string }[]>([]),
    [planId, setPlanId] = useState("");
  const [versions, setVersions] = useState<Version[]>([]),
    [revision, setRevision] = useState(0);
  const [error, setError] = useState(""),
    [message, setMessage] = useState("");
  const [dialog, setDialog] = useState<"publish" | "bind" | null>(null),
    [saving, setSaving] = useState(false);
  const [limits, setLimits] = useState("{}"),
    [reason, setReason] = useState("");
  const [tenantId, setTenantId] = useState(""),
    [subscriptionId, setSubscriptionId] = useState(""),
    [versionId, setVersionId] = useState(0);
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    apiFetch("/platform/plans?page_size=100", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setPlans(data.results);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [canRead]);
  useEffect(() => {
    if (!planId || !canRead) return;
    const controller = new AbortController();
    setError("");
    apiFetch(`/platform/plans/${planId}/versions?page_size=100`, {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setVersions(data.results);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [planId, revision, canRead]);
  async function confirm() {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const path =
        dialog === "publish"
          ? `/platform/plans/${planId}/versions`
          : `/platform/organizations/${tenantId}/subscription-version`;
      const payload =
        dialog === "publish"
          ? { limits: JSON.parse(limits), reason }
          : { subscription_id: subscriptionId, version_id: versionId, reason };
      await read(
        await apiFetch(path, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }),
      );
      setMessage(
        dialog === "publish"
          ? "Immutable version published. Existing subscriptions are unchanged."
          : "Published terms bound. No payment was collected or marked paid.",
      );
      setDialog(null);
      setRevision((value) => value + 1);
      setReason("");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setSaving(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">Billing read permission is required.</Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Plan versions and contract terms</Typography>
      <Alert severity="info">
        Publication snapshots prices, currency, features, products and limits.
        Versions cannot be edited. Binding is limited to onboarding or trial
        subscriptions without a payment quote.
      </Alert>
      {error && !dialog && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success">{message}</Alert>}
      <TextField
        select
        label="Plan"
        value={planId}
        onChange={(event) => {
          setPlanId(event.target.value);
          setVersions([]);
        }}
      >
        {plans.map((plan) => (
          <MenuItem value={plan.id} key={plan.id}>
            {plan.name}
          </MenuItem>
        ))}
      </TextField>
      {canManage && (
        <Button
          variant="contained"
          disabled={!planId}
          onClick={() => {
            setDialog("publish");
            setReason("");
          }}
        >
          Publish current plan
        </Button>
      )}
      {planId && !versions.length && (
        <Typography>No published versions for this plan.</Typography>
      )}
      {versions.map((version) => (
        <Paper key={version.id} sx={{ p: 3 }}>
          <Typography variant="h6">Version {version.number}</Typography>
          <Typography variant="caption">
            Published {version.published_at}
          </Typography>
          <Typography
            component="pre"
            variant="body2"
            sx={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
          >
            {JSON.stringify(version.definition, null, 2)}
          </Typography>
          {canManage && (
            <Button
              onClick={() => {
                setVersionId(version.id);
                setDialog("bind");
                setReason("");
              }}
            >
              Bind to eligible subscription
            </Button>
          )}
        </Paper>
      ))}
      <Dialog
        open={!!dialog}
        onClose={() => {
          if (!saving) setDialog(null);
        }}
        fullWidth
        maxWidth="sm"
      >
        <DialogTitle>
          {dialog === "publish"
            ? "Publish immutable terms"
            : "Bind published terms"}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {dialog === "publish" ? (
              <TextField
                label="Usage limits JSON"
                multiline
                minRows={6}
                value={limits}
                onChange={(event) => setLimits(event.target.value)}
                helperText="Monthly counters: api_requests, documents, ai_tokens, automation_executions. Resource budgets: users, companies, branches, storage_bytes, integration_connections. Storage covers canonical document records; connections cover ERP and WhatsApp records."
              />
            ) : (
              <>
                <TextField
                  label="Organization ID"
                  value={tenantId}
                  onChange={(event) => setTenantId(event.target.value)}
                />
                <TextField
                  label="Subscription ID"
                  value={subscriptionId}
                  onChange={(event) => setSubscriptionId(event.target.value)}
                />
              </>
            )}
            <TextField
              label="Change justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              helperText="At least 8 characters; audited."
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={saving} onClick={() => setDialog(null)}>
            Cancel
          </Button>
          <Button
            disabled={
              saving ||
              reason.trim().length < 8 ||
              (dialog === "bind" && (!tenantId || !subscriptionId))
            }
            onClick={() => void confirm()}
          >
            Confirm terms
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
