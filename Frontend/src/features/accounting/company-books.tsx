"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { HistoricalOpeningPanel } from "./historical-opening";
import { RecoveredJournals } from "./recovered-journals";

type Action =
  | "account"
  | "update_account"
  | "period"
  | "activate"
  | "close"
  | "reopen"
  | "lock"
  | "post"
  | "opening"
  | "history";
type Row = {
  id: string;
  name: string;
  code?: string;
  account_type?: string;
  period_start?: string;
  period_end?: string;
  status?: string;
  is_active?: boolean;
  updated_at?: string;
  debit?: string;
  credit?: string;
  net?: string;
};
type Listing = {
  count: number;
  results: Row[];
  starts_on: string | null;
  currency: string;
  can_manage: boolean;
  can_activate: boolean;
};
type HistoricalPreview = {
  fingerprint: string;
  journals: { id: string; number: string; date: string; debit: string }[];
};
const titles: Record<Action, string> = {
  account: "Create company account",
  update_account: "Edit company account",
  period: "Create fiscal period",
  activate: "Activate company books",
  close: "Close fiscal period",
  reopen: "Reopen fiscal period",
  lock: "Lock fiscal period",
  post: "Post a balanced manual journal",
  opening: "Post reviewed opening balances",
  history: "Review historical journal attribution",
};

async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}

export function CompanyBooksPanel({ company }: { company: string }) {
  const base = `/accounting/companies/${company}`;
  const [section, setSection] = useState<
    "chart" | "calendar" | "trial-balance"
  >("chart");
  const [asOf, setAsOf] = useState("");
  const [reportDate, setReportDate] = useState("");
  const [listing, setListing] = useState<Listing>();
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [dialog, setDialog] = useState<{
    action: Action;
    row?: Row;
    key: string;
  }>();
  const [review, setReview] = useState<HistoricalPreview>();
  const [lineCount, setLineCount] = useState(2);
  const [showReconciliation, setShowReconciliation] = useState(false);
  const [showRecovered, setShowRecovered] = useState(false);
  const [history, setHistory] = useState({ journal_id: "", currency: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (section === "trial-balance" && !reportDate) return;
    const controller = new AbortController();
    apiFetch(
      `${base}/books?section=${section}&page=${page}&as_of=${encodeURIComponent(reportDate)}`,
      {
        cache: "no-store",
        signal: controller.signal,
      },
    )
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setListing(data);
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [base, section, page, revision, reportDate]);

  function open(action: Action, row?: Row) {
    setDialog({ action, row, key: crypto.randomUUID() });
    setHistory({ journal_id: "", currency: listing?.currency || "" });
    setReview(undefined);
    setLineCount(2);
    setError("");
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!dialog) return;
    const form = Object.fromEntries(
      new FormData(event.currentTarget).entries(),
    );
    const action = dialog.action;
    setBusy(true);
    setError("");
    try {
      if (action === "history" && !review) {
        setReview(
          await read(
            await apiFetch(
              `${base}/historical-books?${new URLSearchParams(history)}`,
              { cache: "no-store" },
            ),
          ),
        );
        return;
      }
      let payload: object = { ...form, action };
      if (action === "activate") payload = { ...form, action, confirm: true };
      if (dialog.row)
        payload = {
          ...form,
          action,
          period_id: dialog.row.id,
          expected_status: dialog.row.status,
        };
      if (action === "update_account" && dialog.row)
        payload = {
          ...form,
          action,
          account_id: dialog.row.id,
          expected_updated_at: dialog.row.updated_at,
          is_active: form.is_active === "on",
        };
      if (action === "post" || action === "opening")
        payload = {
          action,
          reason: form.reason,
          branch_id: form.branch_id,
          date: form.date,
          description: form.description,
          request_key: dialog.key,
          evidence_reference: form.evidence_reference,
          confirm: action === "opening",
          lines: Array.from({ length: lineCount }, (_, index) => ({
            account_id: form[`account_${index}`],
            debit: form[`debit_${index}`],
            credit: form[`credit_${index}`],
          })),
        };
      if (action === "history" && review)
        payload = {
          ...form,
          ...history,
          fingerprint: review.fingerprint,
          confirm: true,
        };
      if (action === "account" && !form.parent_id)
        payload = { ...form, action, parent_id: null };
      await read(
        await apiFetch(
          `${base}/${action === "history" ? "historical-books" : "books"}`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          },
        ),
      );
      setDialog(undefined);
      setRevision((value) => value + 1);
      window.dispatchEvent(new Event("kriyopay:data-changed"));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const dateField = (name: string, label: string) => (
    <TextField
      required
      name={name}
      label={label}
      type="date"
      slotProps={{ inputLabel: { shrink: true } }}
    />
  );
  return (
    <Stack spacing={2} sx={{ mb: 3 }}>
      <Typography variant="h6">Company books</Typography>
      {!dialog && error && <Alert severity="error">{error}</Alert>}
      {listing && (
        <Typography>
          {listing.currency} ·{" "}
          {listing.starts_on
            ? `Active from ${listing.starts_on}`
            : "Setup in progress"}
        </Typography>
      )}
      <Stack direction="row" spacing={1} sx={{ flexWrap: "wrap" }}>
        <Button
          aria-pressed={section === "chart"}
          onClick={() => {
            setSection("chart");
            setPage(1);
            setListing(undefined);
          }}
        >
          Chart of accounts
        </Button>
        <Button
          aria-pressed={section === "calendar"}
          onClick={() => {
            setSection("calendar");
            setPage(1);
            setListing(undefined);
          }}
        >
          Fiscal calendar
        </Button>
        {(listing?.starts_on || section === "trial-balance") && (
          <Button
            aria-pressed={section === "trial-balance"}
            onClick={() => {
              setSection("trial-balance");
              setPage(1);
              setListing(undefined);
              setError("");
            }}
          >
            Company trial balance
          </Button>
        )}
        {section !== "trial-balance" && listing?.can_manage && (
          <>
            <Button
              onClick={() => open(section === "chart" ? "account" : "period")}
            >
              {titles[section === "chart" ? "account" : "period"]}
            </Button>
            {listing.starts_on ? (
              <>
                <Button onClick={() => open("post")}>{titles.post}</Button>
                {listing.can_activate && (
                  <Button onClick={() => open("opening")}>
                    {titles.opening}
                  </Button>
                )}
                {listing.can_activate && (
                  <Button onClick={() => open("history")}>
                    {titles.history}
                  </Button>
                )}
              </>
            ) : (
              listing.can_activate && (
                <Button onClick={() => open("activate")}>
                  {titles.activate}
                </Button>
              )
            )}
          </>
        )}
      </Stack>
      {section === "trial-balance" && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            setPage(1);
            setReportDate(asOf);
            setError("");
            setRevision((value) => value + 1);
          }}
        >
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
            <TextField
              required
              type="date"
              label="Trial balance as of"
              value={asOf}
              onChange={(event) => setAsOf(event.target.value)}
              slotProps={{ inputLabel: { shrink: true } }}
            />
            <Button type="submit" disabled={!asOf}>
              Run trial balance
            </Button>
          </Stack>
        </form>
      )}
      {listing?.results.map((row) => (
        <Stack
          key={row.id}
          direction="row"
          spacing={1}
          sx={{ alignItems: "center", flexWrap: "wrap" }}
        >
          <Typography>
            {row.code || row.period_start} · {row.name} ·{" "}
            {section === "trial-balance"
              ? `Debit ${row.debit} · Credit ${row.credit} · Net debit ${row.net}`
              : row.account_type || `${row.period_end} · ${row.status}`}
          </Typography>
          {row.code && section === "chart" && (
            <Typography variant="caption">{row.id}</Typography>
          )}
          {row.code && row.is_active === false && (
            <Typography variant="caption">Inactive</Typography>
          )}
          {row.code && listing.can_manage && (
            <Button onClick={() => open("update_account", row)}>
              Edit account
            </Button>
          )}
          {listing.can_manage && row.status === "OPEN" && (
            <Button onClick={() => open("close", row)}>Close</Button>
          )}
          {listing.can_activate && row.status === "CLOSED" && (
            <>
              <Button onClick={() => open("reopen", row)}>Reopen</Button>
              <Button onClick={() => open("lock", row)}>Lock</Button>
            </>
          )}
        </Stack>
      ))}
      {listing && (
        <Stack direction="row">
          <Button disabled={page === 1} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          <Button
            disabled={25 * page >= listing.count}
            onClick={() => setPage(page + 1)}
          >
            Next
          </Button>
        </Stack>
      )}
      {listing?.starts_on && listing.can_activate && (
        <Button
          aria-expanded={showReconciliation}
          onClick={() => setShowReconciliation((value) => !value)}
        >
          Historical opening reconciliation
        </Button>
      )}
      {showReconciliation && <HistoricalOpeningPanel company={company} />}
      {listing?.can_activate && listing.starts_on && (
        <Button
          aria-expanded={showRecovered}
          onClick={() => setShowRecovered((value) => !value)}
        >
          Recovered journals
        </Button>
      )}
      {showRecovered && <RecoveredJournals company={company} />}
      <Dialog
        open={!!dialog}
        onClose={() => {
          if (!busy) setDialog(undefined);
        }}
        fullWidth
        maxWidth="sm"
      >
        {dialog && (
          <form onSubmit={save} key={dialog.key}>
            <DialogTitle>{titles[dialog.action]}</DialogTitle>
            <DialogContent>
              <Stack spacing={2} sx={{ pt: 1 }}>
                {error && <Alert severity="error">{error}</Alert>}
                {dialog.action === "account" && (
                  <>
                    <TextField required name="code" label="Account code" />
                    <TextField required name="name" label="Account name" />
                    <TextField
                      select
                      required
                      name="account_type"
                      label="Account type"
                      defaultValue="ASSET"
                    >
                      {[
                        "ASSET",
                        "LIABILITY",
                        "EQUITY",
                        "REVENUE",
                        "EXPENSE",
                        "COGS",
                      ].map((value) => (
                        <MenuItem key={value} value={value}>
                          {value}
                        </MenuItem>
                      ))}
                    </TextField>
                    <TextField
                      name="parent_id"
                      label="Parent account ID (optional)"
                    />
                  </>
                )}
                {dialog.action === "period" && (
                  <>
                    <TextField
                      required
                      name="name"
                      label="Fiscal period name"
                    />
                    {dateField("period_start", "Start date")}
                    {dateField("period_end", "End date")}
                    <TextField
                      required
                      name="fiscal_year"
                      label="Fiscal year"
                      type="number"
                    />
                  </>
                )}
                {dialog.action === "activate" && (
                  <>
                    <Alert severity="info">
                      From this date, posting requires the company chart and an
                      open company fiscal period. Existing journals must precede
                      this date.
                    </Alert>
                    {dateField("starts_on", "Book start date")}
                  </>
                )}
                {(["post", "opening"] as const).some(
                  (action) => action === dialog.action,
                ) && (
                  <>
                    <TextField
                      required
                      name="branch_id"
                      label="Posting branch ID"
                    />
                    {dateField("date", "Posting date")}
                    <TextField
                      required
                      name="description"
                      label="Journal description"
                    />
                    {dialog.action === "opening" && (
                      <TextField
                        required
                        name="evidence_reference"
                        label="Reviewed opening balance evidence reference"
                        helperText={`Use the book start date: ${listing?.starts_on}`}
                      />
                    )}
                    <Typography>
                      Enter one debit or credit per line ({listing?.currency}).
                    </Typography>
                    {Array.from({ length: lineCount }, (_, index) => (
                      <Stack
                        key={index}
                        spacing={1}
                        direction={{ xs: "column", sm: "row" }}
                      >
                        <TextField
                          required
                          name={`account_${index}`}
                          label={`Line ${index + 1} account ID`}
                        />
                        <TextField
                          required
                          name={`debit_${index}`}
                          label={`Line ${index + 1} debit`}
                          defaultValue="0"
                        />
                        <TextField
                          required
                          name={`credit_${index}`}
                          label={`Line ${index + 1} credit`}
                          defaultValue="0"
                        />
                      </Stack>
                    ))}
                    <Stack direction="row">
                      <Button
                        type="button"
                        disabled={lineCount >= 100}
                        onClick={() => setLineCount(lineCount + 1)}
                      >
                        Add journal line
                      </Button>
                      <Button
                        type="button"
                        disabled={lineCount <= 2}
                        onClick={() => setLineCount(lineCount - 1)}
                      >
                        Remove last line
                      </Button>
                    </Stack>
                  </>
                )}
                {dialog.action === "history" && (
                  <>
                    <TextField
                      required
                      disabled={!!review}
                      label="Legacy journal ID"
                      value={history.journal_id}
                      onChange={(event) =>
                        setHistory({
                          ...history,
                          journal_id: event.target.value,
                        })
                      }
                    />
                    <TextField
                      required
                      disabled={!!review}
                      label="Verified currency"
                      value={history.currency}
                      onChange={(event) =>
                        setHistory({ ...history, currency: event.target.value })
                      }
                    />
                    {review?.journals.map((row) => (
                      <Typography key={row.id}>
                        {row.number} · {row.date} · {history.currency}{" "}
                        {row.debit}
                      </Typography>
                    ))}
                    {review && (
                      <TextField
                        required
                        name="evidence_reference"
                        label="Reviewed source evidence reference"
                      />
                    )}
                  </>
                )}
                {dialog.action === "update_account" && dialog.row && (
                  <>
                    <TextField
                      required
                      name="name"
                      label="Account name"
                      defaultValue={dialog.row.name}
                    />
                    <FormControlLabel
                      label="Account is active"
                      control={
                        <Checkbox
                          name="is_active"
                          defaultChecked={dialog.row.is_active}
                        />
                      }
                    />
                  </>
                )}
                {dialog.row && dialog.action !== "update_account" && (
                  <Typography>
                    {dialog.row.name} · {dialog.row.period_start} to{" "}
                    {dialog.row.period_end}
                  </Typography>
                )}
                {dialog.action !== "history" && (
                  <TextField
                    required
                    name="reason"
                    label="Justification"
                    slotProps={{ htmlInput: { minLength: 8 } }}
                  />
                )}
              </Stack>
            </DialogContent>
            <DialogActions>
              <Button disabled={busy} onClick={() => setDialog(undefined)}>
                Cancel
              </Button>
              <Button disabled={busy} type="submit">
                {dialog.action === "history" && !review
                  ? "Preview evidence"
                  : "Confirm action"}
              </Button>
            </DialogActions>
          </form>
        )}
      </Dialog>
    </Stack>
  );
}
