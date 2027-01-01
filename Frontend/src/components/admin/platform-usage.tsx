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
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
import { PlatformWorkspace } from "./platform-workspace";
type Reservation = {
  id: string;
  tenant_id: string;
  capacity: number;
  actual_quantity: number | null;
  status: string;
  created_at: string;
  period_start: string;
};
type Budgets = {
  actual: Record<string, number>;
  limits: Record<string, number | null>;
  scope: Record<string, string>;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformUsage({
  organization = "",
}: {
  organization?: string;
}) {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("usage.read"),
    canManage = !!identity?.capabilities.includes("usage.manage");
  const [rows, setRows] = useState<Reservation[]>([]),
    [budgets, setBudgets] = useState<Budgets | null>(null),
    [page, setPage] = useState(1),
    [count, setCount] = useState(0),
    [revision, setRevision] = useState(0),
    [selected, setSelected] = useState<Reservation | null>(null),
    [quantity, setQuantity] = useState(0),
    [evidence, setEvidence] = useState(""),
    [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    setError("");
    const requests = [
      `/platform/usage-reservations?page=${page}${organization ? `&tenant_id=${encodeURIComponent(organization)}` : ""}`,
      ...(organization
        ? [
            `/platform/organizations/${encodeURIComponent(organization)}/resource-budgets`,
          ]
        : []),
    ];
    Promise.all(
      requests.map((path) =>
        apiFetch(path, { signal: controller.signal, cache: "no-store" }).then(
          read,
        ),
      ),
    )
      .then(([reservations, resourceBudgets]) => {
        if (!controller.signal.aborted) {
          setRows(reservations.results);
          setCount(reservations.count);
          setBudgets(resourceBudgets || null);
        }
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [canRead, organization, page, revision]);
  async function settle() {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      await read(
        await apiFetch("/platform/usage-reservations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            reservation_id: selected.id,
            actual_quantity: quantity,
            evidence_reference: evidence,
            reason,
            confirm: true,
          }),
        }),
      );
      setSelected(null);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">Usage reading permission is required.</Alert>
    );
  return (
    <Stack spacing={3}>
      {error && !selected && <Alert severity="error">{error}</Alert>}
      {budgets && (
        <Paper sx={{ p: 3 }}>
          <Typography variant="h5">Current resource budgets</Typography>
          {Object.entries(budgets.actual).map(([key, value]) => (
            <Typography key={key}>
              {key.replaceAll("_", " ")}: {value.toLocaleString()}
              {key !== "reserved_user_seats" &&
                ` / ${budgets.limits[key] === null || budgets.limits[key] === undefined ? "Unlimited" : budgets.limits[key].toLocaleString()}`}
            </Typography>
          ))}
          <Alert severity="info">
            Storage budgets count canonical document records; connection budgets
            count ERP and WhatsApp records. Other private assets and provider
            configurations are outside these gauges. Reserved user seats include
            pending invitations without double-counting active members.
          </Alert>
        </Paper>
      )}
      <PlatformWorkspace
        key={revision}
        resource="usage"
        organization={organization}
      />
      <Typography variant="h5">AI usage reservations</Typography>
      <Alert severity="info">
        Capacity is reserved before the provider request using conservative
        input and output allowances. Measured usage settles the reservation.
        Timeouts and missing usage reports retain capacity until reconciled
        against provider evidence. This does not charge money.
      </Alert>
      <Button onClick={() => setRevision((value) => value + 1)}>
        Refresh usage observations
      </Button>
      {rows.map((row) => (
        <Paper key={row.id} sx={{ p: 2 }}>
          <Typography>
            {row.status} · {row.capacity.toLocaleString()} capacity · Actual
            usage:{" "}
            {row.actual_quantity === null
              ? "Unknown"
              : row.actual_quantity.toLocaleString()}
          </Typography>
          <Typography>
            Organization: {row.tenant_id} · Period starts {row.period_start}
          </Typography>
          {canManage && row.status !== "SETTLED" && (
            <Button
              disabled={
                row.status === "RESERVED" &&
                Date.now() - Date.parse(row.created_at) < 15 * 60 * 1000
              }
              onClick={() => {
                setSelected(row);
                setQuantity(0);
                setEvidence("");
                setReason("");
                setError("");
              }}
            >
              Reconcile measured usage
            </Button>
          )}
        </Paper>
      ))}
      {!rows.length && (
        <Typography>No AI usage reservations in this scope.</Typography>
      )}
      <Stack direction="row">
        <Button
          disabled={page === 1}
          onClick={() => setPage((value) => value - 1)}
        >
          Previous usage reservations
        </Button>
        <Button
          disabled={page * 25 >= count}
          onClick={() => setPage((value) => value + 1)}
        >
          Next usage reservations
        </Button>
      </Stack>
      <Dialog
        open={!!selected}
        onClose={() => {
          if (!busy) setSelected(null);
        }}
        fullWidth
      >
        <DialogTitle>Reconcile provider usage</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            <Alert severity="warning">
              Use a reviewed provider usage statement. Settled quantities are
              append-only. Do not release capacity merely because a request
              timed out.
            </Alert>
            <TextField
              label="Measured token quantity"
              type="number"
              value={quantity}
              slotProps={{ htmlInput: { min: 0 } }}
              onChange={(event) => setQuantity(Number(event.target.value))}
            />
            <TextField
              label="Provider usage evidence reference"
              value={evidence}
              onChange={(event) => setEvidence(event.target.value)}
            />
            <TextField
              label="Usage reconciliation justification"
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
              evidence.trim().length < 8 ||
              !Number.isSafeInteger(quantity) ||
              quantity < 0
            }
            onClick={() => void settle()}
          >
            Confirm measured usage
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
