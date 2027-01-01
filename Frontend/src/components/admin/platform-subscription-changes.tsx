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
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { CheckoutResult, loadRazorpay } from "@/lib/razorpay-checkout";
import { usePlatformIdentity } from "./platform-context";
type Subscription = {
  id: string;
  status: string;
  current_period_end: string | null;
  cancel_at_period_end?: boolean;
} | null;
type Transition = {
  id: string;
  status: string;
  amount_minor_units: number;
  currency: string;
  billing_cycle: string;
  available_at: string;
  expires_at: string;
  hold_code: string;
  payment_id: string | null;
};
type Plan = { id: string; name: string; active: boolean };
type Version = {
  id: number;
  number: number;
  definition: Record<string, unknown>;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.detail || data.error || JSON.stringify(data));
  return data;
}
export function PlatformSubscriptionChanges({
  organization,
  subscription,
  onChanged,
}: {
  organization: string;
  subscription: Subscription;
  onChanged: () => void;
}) {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("billing.read"),
    canManage = !!identity?.capabilities.includes("billing.manage");
  const [rows, setRows] = useState<Transition[]>([]),
    [plans, setPlans] = useState<Plan[]>([]),
    [versions, setVersions] = useState<Version[]>([]),
    [revision, setRevision] = useState(0),
    [plan, setPlan] = useState(""),
    [version, setVersion] = useState(""),
    [cycle, setCycle] = useState("MONTHLY");
  const [action, setAction] = useState(""),
    [selected, setSelected] = useState<Transition | null>(null),
    [reason, setReason] = useState(""),
    [recoverOrder, setRecoverOrder] = useState(""),
    [error, setError] = useState(""),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false),
    [confirmation, setConfirmation] = useState<{
      row: Transition;
      result: CheckoutResult;
    } | null>(null);
  const requestKey = useRef({ fingerprint: "", key: "" });
  const base = `/platform/organizations/${encodeURIComponent(organization)}`;
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    Promise.all([
      apiFetch(`${base}/subscription-transitions`, {
        signal: controller.signal,
        cache: "no-store",
      }).then(read),
      apiFetch("/platform/plans?page_size=100", {
        signal: controller.signal,
        cache: "no-store",
      }).then(read),
    ])
      .then(([transitions, catalog]) => {
        if (!controller.signal.aborted) {
          setRows(transitions.results);
          setPlans(catalog.results.filter((row: Plan) => row.active));
        }
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [base, canRead, revision]);
  useEffect(() => {
    if (!plan) {
      setVersions([]);
      return;
    }
    const controller = new AbortController();
    setVersion("");
    apiFetch(`/platform/plans/${plan}/versions?page_size=100`, {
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
  }, [plan]);
  function open(name: string, row: Transition | null = null) {
    setAction(name);
    setSelected(row);
    setReason("");
    setRecoverOrder("");
    setError("");
  }
  function refresh() {
    setRevision((value) => value + 1);
    onChanged();
  }
  async function verify(row: Transition, result: CheckoutResult) {
    const data = await read(
      await apiFetch(`${base}/subscription-transitions/${row.id}/verify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(result),
      }),
    );
    setMessage(
      data.transition?.status === "APPLIED"
        ? "Verified payment applied the frozen contract version."
        : "Payment recorded; the contract requires reconciliation. Do not pay again.",
    );
    setConfirmation(null);
    refresh();
  }
  async function submit() {
    if (!subscription) return;
    setBusy(true);
    setError("");
    try {
      if (action === "schedule") {
        const payload = {
          subscription_id: subscription.id,
          target_version_id: Number(version),
          billing_cycle: cycle,
          confirm: true,
          reason,
        };
        const fingerprint = JSON.stringify(payload);
        if (requestKey.current.fingerprint !== fingerprint)
          requestKey.current = { fingerprint, key: crypto.randomUUID() };
        await read(
          await apiFetch(`${base}/subscription-transitions`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              ...payload,
              request_key: requestKey.current.key,
            }),
          }),
        );
      } else if (action === "cancellation")
        await read(
          await apiFetch(`${base}/subscription-cancellation`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              subscription_id: subscription.id,
              expected_period_end: subscription.current_period_end,
              cancel_at_period_end: !subscription.cancel_at_period_end,
              confirm: true,
              reason,
            }),
          }),
        );
      else if (selected && action === "cancel-change")
        await read(
          await apiFetch(`${base}/subscription-transitions`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              transition_id: selected.id,
              confirm: true,
              reason,
            }),
          }),
        );
      else if (selected && action === "reconcile") {
        const result = await read(
          await apiFetch(
            `${base}/subscription-transitions/${selected.id}/reconcile`,
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ reason }),
            },
          ),
        );
        setMessage(
          result.status === "APPLIED"
            ? "The verified receipt was applied."
            : `Reconciliation remains held: ${result.hold_code}`,
        );
      } else if (selected && ["checkout", "recover"].includes(action)) {
        await loadRazorpay();
        const order = await read(
          await apiFetch(
            `${base}/subscription-transitions/${selected.id}/checkout`,
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                confirm: true,
                reason,
                ...(action === "recover"
                  ? { recover_order_id: recoverOrder }
                  : {}),
              }),
            },
          ),
        );
        const row = selected;
        const checkout = new window.Razorpay!({
          key: order.key_id,
          amount: order.amount,
          currency: order.currency,
          name: order.company_name,
          description: `${order.plan_name} · ${order.billing_cycle}`,
          order_id: order.order_id,
          theme: { color: "#2563eb" },
          handler: async (result: CheckoutResult) => {
            setConfirmation({ row, result });
            setBusy(true);
            try {
              await verify(row, result);
            } catch (reason) {
              setError((reason as Error).message);
            } finally {
              setBusy(false);
            }
          },
          modal: {
            ondismiss: () => {
              setMessage(
                "Checkout closed. Resume the existing order; do not create another charge.",
              );
              refresh();
            },
          },
        });
        checkout.open();
      }
      setAction("");
      refresh();
    } catch (reason) {
      setError((reason as Error).message);
      refresh();
    } finally {
      setBusy(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">Billing reading permission is required.</Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h5">
        Subscription renewal and contract changes
      </Typography>
      <Alert severity="info">
        Changes use a published plan version and a full billing cycle. Active
        paid periods remain in place until renewal. Checkout opens when renewal
        is due; access changes only after verified captured payment. Immediate
        prorated version changes are unavailable.
      </Alert>
      {error && !action && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="info">{message}</Alert>}
      {canManage && subscription && (
        <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
          <Button onClick={() => open("schedule")}>
            Schedule versioned contract change
          </Button>
          {subscription.status === "ACTIVE" && (
            <Button onClick={() => open("cancellation")}>
              {subscription.cancel_at_period_end
                ? "Withdraw renewal cancellation"
                : "Cancel at period end"}
            </Button>
          )}
        </Stack>
      )}
      {subscription?.cancel_at_period_end && (
        <Alert severity="warning">
          Cancellation is scheduled for {subscription.current_period_end}.
          Existing paid access continues until that date.
        </Alert>
      )}
      {rows.map((row) => (
        <Paper key={row.id} sx={{ p: 3 }}>
          <Typography variant="h6">
            {row.status} · {row.currency} {row.amount_minor_units} minor units ·{" "}
            {row.billing_cycle}
          </Typography>
          <Typography>
            Checkout window: {row.available_at} to {row.expires_at}
          </Typography>
          {row.hold_code && (
            <Alert severity="warning">
              {row.hold_code.replaceAll("_", " ")}. Check the provider receipt
              before any further charge.
            </Alert>
          )}
          {canManage && (
            <>
              <Button disabled={busy} onClick={() => refresh()}>
                Refresh contract state
              </Button>
              {row.status === "SCHEDULED" && (
                <Button onClick={() => open("cancel-change", row)}>
                  Cancel scheduled change
                </Button>
              )}
              {["SCHEDULED", "ORDERED"].includes(row.status) && (
                <Button
                  disabled={
                    Date.now() < Date.parse(row.available_at) ||
                    Date.now() > Date.parse(row.expires_at)
                  }
                  onClick={() => open("checkout", row)}
                >
                  {row.status === "ORDERED"
                    ? "Resume existing checkout"
                    : "Review renewal checkout"}
                </Button>
              )}
              {["RECONCILE", "CREATING"].includes(row.status) && (
                <Button onClick={() => open("recover", row)}>
                  Reconcile provider order
                </Button>
              )}
              {row.status === "HELD" && row.payment_id && (
                <Button onClick={() => open("reconcile", row)}>
                  Recheck verified receipt
                </Button>
              )}
            </>
          )}
        </Paper>
      ))}
      {!rows.length && <Typography>No contract changes scheduled.</Typography>}
      {confirmation && (
        <Button
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await verify(confirmation.row, confirmation.result);
            } catch (reason) {
              setError((reason as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          Retry server payment verification
        </Button>
      )}
      <Dialog
        open={!!action}
        onClose={() => {
          if (!busy) setAction("");
        }}
        fullWidth
      >
        <DialogTitle>
          Review subscription {action.replaceAll("-", " ")}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {action === "schedule" && (
              <>
                <TextField
                  select
                  label="Target plan"
                  value={plan}
                  onChange={(event) => setPlan(event.target.value)}
                >
                  {plans.map((row) => (
                    <MenuItem key={row.id} value={row.id}>
                      {row.name}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField
                  select
                  label="Published contract version"
                  value={version}
                  onChange={(event) => setVersion(event.target.value)}
                >
                  {versions.map((row) => (
                    <MenuItem key={row.id} value={String(row.id)}>
                      Version {row.number} · {String(row.definition.currency)} ·{" "}
                      {String(row.definition.name)}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField
                  select
                  label="Renewal billing cycle"
                  value={cycle}
                  onChange={(event) => setCycle(event.target.value)}
                >
                  {["MONTHLY", "QUARTERLY", "SEMI_ANNUAL", "ANNUAL"].map(
                    (value) => (
                      <MenuItem key={value} value={value}>
                        {value.replaceAll("_", " ")}
                      </MenuItem>
                    ),
                  )}
                </TextField>
                {version && (
                  <Typography>
                    Published price:{" "}
                    {String(
                      versions.find((row) => String(row.id) === version)
                        ?.definition[
                        (
                          {
                            MONTHLY: "monthly_price",
                            QUARTERLY: "quarterly_price",
                            SEMI_ANNUAL: "semi_annual_price",
                            ANNUAL: "annual_price",
                          } as Record<string, string>
                        )[cycle]
                      ] ?? "Unpriced",
                    )}{" "}
                    minor units. Resource limits are checked before checkout and
                    settlement.
                  </Typography>
                )}
              </>
            )}
            {action === "cancellation" && (
              <Alert severity="warning">
                {subscription?.cancel_at_period_end ? "Withdraw" : "Schedule"}{" "}
                cancellation at the end of the current paid period. This affects
                the base contract; independently billed products keep their own
                subscriptions.
              </Alert>
            )}
            {["checkout", "recover"].includes(action) && (
              <Alert severity="warning">
                Confirm a full-cycle charge of {selected?.currency}{" "}
                {selected?.amount_minor_units} minor units. A verified payment
                may be held for reconciliation if the organization or resource
                counts change.
              </Alert>
            )}
            {action === "recover" && (
              <>
                <Alert severity="info">
                  Look up the existing order in the payment provider. The server
                  verifies its frozen amount, currency and unique receipt before
                  reusing it. No replacement order is created.
                </Alert>
                <TextField
                  label="Existing provider order ID"
                  value={recoverOrder}
                  onChange={(event) => setRecoverOrder(event.target.value)}
                />
              </>
            )}
            <TextField
              label="Subscription change justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setAction("")}>
            Close
          </Button>
          <Button
            disabled={
              busy ||
              reason.trim().length < 8 ||
              (action === "schedule" && !version) ||
              (action === "recover" && !recoverOrder)
            }
            onClick={() => void submit()}
          >
            Confirm subscription action
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
