"use client";

import { useEffect, useRef, useState } from "react";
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

type Plan = { id: string; name: string; trial_days: number };
export function PlatformProvisioning({ onCreated }: { onCreated: () => void }) {
  const [open, setOpen] = useState(false);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [form, setForm] = useState({
    company_name: "",
    owner_name: "",
    owner_email: "",
    plan_id: "",
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const operation = useRef({ key: "", payload: "" });
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    apiFetch("/platform/provisioning-plans?page_size=100", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        if (!response.ok)
          throw new Error("Active provisioning plans could not be loaded.");
        return response.json();
      })
      .then((data) => {
        if (!controller.signal.aborted) setPlans(data.results);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [open]);
  async function create() {
    const payload = JSON.stringify(form);
    if (operation.current.payload !== payload)
      operation.current = { payload, key: crypto.randomUUID() };
    setSaving(true);
    setError("");
    try {
      const response = await apiFetch("/platform/organizations", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": operation.current.key,
        },
        body: payload,
      });
      const data = await response.json();
      if (!response.ok)
        throw new Error(data.detail || data.error || JSON.stringify(data));
      operation.current = { key: "", payload: "" };
      setForm({
        company_name: "",
        owner_name: "",
        owner_email: "",
        plan_id: "",
      });
      setOpen(false);
      onCreated();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <>
      <Button
        variant="contained"
        onClick={() => {
          setError("");
          setOpen(true);
        }}
      >
        Onboard organization
      </Button>
      <Dialog
        open={open}
        onClose={() => {
          if (!saving) setOpen(false);
        }}
        fullWidth
        maxWidth="sm"
      >
        <DialogTitle>Onboard organization</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            <Alert severity="info">
              The owner receives a password-setup invitation. Plans with a trial
              start in trial status; other plans start in onboarding. This does
              not collect or mark any payment as paid.
            </Alert>
            {error && <Alert severity="error">{error}</Alert>}
            {(["company_name", "owner_name", "owner_email"] as const).map(
              (key) => (
                <TextField
                  required
                  key={key}
                  label={
                    {
                      company_name: "Organization name",
                      owner_name: "Owner name",
                      owner_email: "Owner email",
                    }[key]
                  }
                  type={key === "owner_email" ? "email" : "text"}
                  value={form[key]}
                  disabled={saving}
                  onChange={(event) =>
                    setForm((value) => ({
                      ...value,
                      [key]: event.target.value,
                    }))
                  }
                />
              ),
            )}
            <TextField
              required
              select
              label="Subscription plan"
              value={form.plan_id}
              disabled={saving}
              onChange={(event) =>
                setForm((value) => ({ ...value, plan_id: event.target.value }))
              }
            >
              {plans.map((plan) => (
                <MenuItem key={plan.id} value={plan.id}>
                  {plan.name}
                  {plan.trial_days ? ` · ${plan.trial_days} day trial` : ""}
                </MenuItem>
              ))}
            </TextField>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={saving} onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button
            disabled={
              saving || Object.values(form).some((value) => !value.trim())
            }
            onClick={() => void create()}
          >
            Create and invite owner
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
