"use client";

import { useRef, useState } from "react";
import {
  Alert,
  Button,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";

type Source = { id: string; code: string; name: string; net: string };
type Balances = { currency: string; starts_on: string; accounts: Source[] };
type Preview = {
  fingerprint: string;
  total_debit: string;
  currency: string;
  journal_id?: string;
};

async function read(response: Response) {
  const body = await response.json();
  if (!response.ok) throw new Error(body.detail || JSON.stringify(body));
  return body;
}

export function HistoricalOpeningPanel({ company }: { company: string }) {
  const path = `/accounting/companies/${company}/historical-opening`;
  const requestKey = useRef("");
  const [balances, setBalances] = useState<Balances>();
  const [targets, setTargets] = useState<Record<string, string>>({});
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [branch, setBranch] = useState("");
  const [evidence, setEvidence] = useState("");
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function invalidate() {
    setPreview(undefined);
    requestKey.current = "";
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function load() {
    return run(async () => {
      const result = await read(await apiFetch(path, { cache: "no-store" }));
      setBalances(result);
      setTargets({});
      setAmounts({});
      invalidate();
    });
  }

  function review(confirm: boolean) {
    return run(async () => {
      requestKey.current ||= crypto.randomUUID();
      setPreview(
        await read(
          await apiFetch(path, {
            method: "POST",
            body: JSON.stringify({
              branch_id: branch,
              evidence_reference: evidence,
              reason,
              request_key: requestKey.current,
              mapping: balances?.accounts.map((row) => ({
                source: row.id,
                target: targets[row.id],
                expected_net: amounts[row.id],
              })),
              fingerprint: preview?.fingerprint,
              confirm,
            }),
          }),
        ),
      );
      if (confirm) window.dispatchEvent(new Event("kriyopay:data-changed"));
    });
  }

  const incomplete =
    !balances?.accounts.length ||
    balances.accounts.some(
      (row) => !targets[row.id]?.trim() || !amounts[row.id]?.trim(),
    );
  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Stack spacing={2}>
        <Typography variant="h6">
          Reconcile historical opening balances
        </Typography>
        <Typography>
          Match the legacy balances to the company chart and enter the amounts
          from your reviewed trial balance. Credit balances use negative values.
        </Typography>
        {error && <Alert severity="error">{error}</Alert>}
        <Button disabled={busy} onClick={() => void load()}>
          Load verified legacy balances
        </Button>
        {balances && (
          <>
            <Typography>
              Opening date {balances.starts_on} · {balances.currency}
            </Typography>
            {!balances.accounts.length && (
              <Typography>
                No nonzero classified balances to migrate.
              </Typography>
            )}
            {balances.accounts.map((row) => (
              <Stack
                key={row.id}
                direction={{ xs: "column", sm: "row" }}
                spacing={1}
              >
                <Typography sx={{ flex: 1 }}>
                  {row.code} · {row.name} · {row.net}
                </Typography>
                <TextField
                  label={`Target account ID for ${row.code}`}
                  value={targets[row.id] || ""}
                  disabled={busy || !!preview?.journal_id}
                  onChange={(event) => {
                    setTargets({ ...targets, [row.id]: event.target.value });
                    invalidate();
                  }}
                />
                <TextField
                  label={`Reviewed net for ${row.code}`}
                  value={amounts[row.id] || ""}
                  disabled={busy || !!preview?.journal_id}
                  onChange={(event) => {
                    setAmounts({ ...amounts, [row.id]: event.target.value });
                    invalidate();
                  }}
                />
              </Stack>
            ))}
            <TextField
              label="Opening branch ID"
              value={branch}
              disabled={busy}
              onChange={(event) => {
                setBranch(event.target.value);
                invalidate();
              }}
            />
            <TextField
              label="Source trial balance reference"
              value={evidence}
              disabled={busy}
              onChange={(event) => {
                setEvidence(event.target.value);
                invalidate();
              }}
            />
            <TextField
              label="Opening reconciliation justification"
              value={reason}
              disabled={busy}
              onChange={(event) => {
                setReason(event.target.value);
                invalidate();
              }}
            />
            <Button
              disabled={
                busy ||
                incomplete ||
                !branch ||
                evidence.trim().length < 8 ||
                reason.trim().length < 8 ||
                !!preview?.journal_id
              }
              onClick={() => void review(false)}
            >
              Preview reconciled opening
            </Button>
            {preview && (
              <Alert severity={preview.journal_id ? "success" : "info"}>
                {preview.journal_id
                  ? `Opening journal ${preview.journal_id}`
                  : `Balanced opening · ${preview.currency} ${preview.total_debit} total debit`}
              </Alert>
            )}
            {preview && !preview.journal_id && (
              <Button disabled={busy} onClick={() => void review(true)}>
                Confirm and post reconciled opening
              </Button>
            )}
          </>
        )}
      </Stack>
    </Paper>
  );
}
