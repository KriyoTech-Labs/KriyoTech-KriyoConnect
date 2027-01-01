"use client";

import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import Link from "next/link";
import { apiFetch } from "@/lib/api";

type Draft = {
  id: string;
  entry_number: string;
  date: string;
  currency: string;
  total_debit: string;
  status: string;
  fingerprint: string;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}

export function RecoveredJournals({ company }: { company: string }) {
  const endpoint = `/accounting/companies/${company}/books`;
  const [result, setResult] = useState<{ results: Draft[]; count: number }>();
  const [selected, setSelected] = useState<Draft>();
  const [page, setPage] = useState(1);
  const [reload, setReload] = useState(0);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    apiFetch(`${endpoint}?section=recovered&page=${page}`, {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setResult(data);
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [endpoint, page, reload]);

  async function post() {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      await read(
        await apiFetch(endpoint, {
          method: "POST",
          body: JSON.stringify({
            action: "post_recovered",
            journal_id: selected.id,
            fingerprint: selected.fingerprint,
            confirm: true,
            reason,
          }),
        }),
      );
      setSelected(undefined);
      setReload((value) => value + 1);
      window.dispatchEvent(new Event("kriyopay:data-changed"));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Stack spacing={2}>
        <Typography variant="h6">Recovered journals</Typography>
        {error && <Alert severity="error">{error}</Alert>}
        {result?.count === 0 && (
          <Typography>
            No recovery drafts have been created for this company.
          </Typography>
        )}
        {result?.results.map((row) => (
          <Stack
            key={row.id}
            direction="row"
            sx={{ alignItems: "center", flexWrap: "wrap" }}
            spacing={1}
          >
            <Typography>
              {row.entry_number} · {row.date} · {row.currency} {row.total_debit}{" "}
              · {row.status}
            </Typography>
            {row.status === "DRAFT" && (
              <>
                <Button
                  component={Link}
                  href={`/accounting?register=journal&record=${encodeURIComponent(row.id)}`}
                  target="_blank"
                  rel="noopener"
                >
                  Review journal lines
                </Button>
                <Button
                  disabled={busy}
                  onClick={() => {
                    setSelected(row);
                    setReason("");
                  }}
                >
                  Approve journal posting
                </Button>
              </>
            )}
          </Stack>
        ))}
        {result && result.count > 25 && (
          <Stack direction="row">
            <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <Button
              disabled={page * 25 >= result.count}
              onClick={() => setPage(page + 1)}
            >
              Next
            </Button>
          </Stack>
        )}
        {selected && (
          <Stack spacing={1}>
            <Typography>
              Post recovered journal {selected.entry_number} in its original
              open period.
            </Typography>
            <TextField
              label="Recovered journal posting justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              disabled={busy}
            />
            <Button
              disabled={busy || reason.trim().length < 8}
              onClick={() => void post()}
            >
              Confirm recovered journal posting
            </Button>
          </Stack>
        )}
      </Stack>
    </Paper>
  );
}
