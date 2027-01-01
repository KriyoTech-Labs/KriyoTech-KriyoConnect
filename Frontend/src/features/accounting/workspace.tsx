"use client";

import { useEffect, useState } from "react";
import Drawer from "@mui/material/Drawer";
import IconButton from "@mui/material/IconButton";
import { Alert, Button, MenuItem, Stack, TextField } from "@mui/material";
import { X } from "lucide-react";
import { RegisterState } from "@/components/enterprise-page";
import { ListPagination } from "@/components/list-pagination";
import { StatusBadge, type StatusTone } from "@/components/status-badge";
import {
  WorkspaceRegister,
  type Register,
} from "@/components/workspace-register";
import { useLanguage } from "@/components/language-provider";
import { apiFetch } from "@/lib/api";
import { apiError } from "@/lib/finance";
import { activeRegisterFilters } from "@/lib/register-filters";
import { CompanyBooksPanel } from "./company-books";

const accounts: Register = {
  name: "Chart of accounts",
  endpoint: "/accounting/accounts",
  filters: activeRegisterFilters,
  columns: [
    ["code", "Code"],
    ["name", "Account"],
    ["account_type", "Type"],
    ["normal_balance", "Normal balance"],
    ["is_active", "Status"],
  ],
};
const journalTones: Record<string, StatusTone> = {
  DRAFT: "neutral",
  POSTED: "success",
  REVERSED: "information",
  VOIDED: "neutral",
};
const journal: Register = {
  name: "Journal entries",
  endpoint: "/accounting/journal",
  dateRange: true,
  numeric: ["total_debit", "total_credit"],
  status: { field: "status", tones: journalTones },
  filters: [
    ["DRAFT", "Draft"],
    ["POSTED", "Posted"],
    ["REVERSED", "Reversed"],
    ["VOIDED", "Voided"],
  ],
  columns: [
    ["entry_number", "Entry"],
    ["date", "Date"],
    ["description", "Description"],
    ["status", "Status"],
    ["total_debit", "Debit"],
    ["total_credit", "Credit"],
    ["book_currency", "Posted currency"],
  ],
};
type JournalDetail = {
  count: number;
  entry: {
    number: string;
    date: string;
    description: string;
    reference: string;
    status: string;
    posted_at: string | null;
    total_debit: string;
    total_credit: string;
    book_currency?: string | null;
  };
  results: {
    id: string;
    number: number;
    account_code: string | null;
    account_name: string | null;
    description: string;
    debit: string;
    credit: string;
  }[];
};

type CompanyActivity = {
  unrecorded_entries: number;
  currencies: {
    currency: string;
    entries: number;
    debit: string;
    credit: string;
  }[];
};

function CompanyJournalActivity({ company }: { company: string }) {
  const { t } = useLanguage();
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [query, setQuery] = useState("");
  const [report, setReport] = useState<CompanyActivity>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!query) return;
    const controller = new AbortController();
    setBusy(true);
    setError("");
    setReport(undefined);
    apiFetch(`/accounting/company-activity?${query}`, {
      signal: controller.signal,
    })
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok)
          throw new Error(apiError(data, "Could not load journal activity."));
        if (!controller.signal.aborted) setReport(data);
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [query]);
  return (
    <Stack spacing={1} sx={{ mb: 2 }}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          setQuery(new URLSearchParams({ company, start, end }).toString());
        }}
      >
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
          <TextField
            required
            type="date"
            label={t("Activity start date")}
            value={start}
            onChange={(event) => setStart(event.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            required
            type="date"
            label={t("Activity end date")}
            value={end}
            onChange={(event) => setEnd(event.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <Button
            type="submit"
            disabled={busy || !start || !end || start > end}
          >
            {t("Show posted journal activity")}
          </Button>
        </Stack>
      </form>
      {error && <Alert severity="error">{error}</Alert>}
      {report?.currencies.map((row) => (
        <p key={row.currency}>
          {row.currency} · {t("Entries")} {row.entries} · {t("Debit")}{" "}
          {row.debit} · {t("Credit")} {row.credit}
        </p>
      ))}
      {report && !report.currencies.length && (
        <p>{t("No posted entries with recorded currency in this range.")}</p>
      )}
      {!!report?.unrecorded_entries && (
        <Alert severity="info">
          {t(
            "Entries excluded from totals because their posted currency is unrecorded",
          )}{" "}
          · {report.unrecorded_entries}
        </Alert>
      )}
    </Stack>
  );
}

export function AccountingWorkspace() {
  const { t, locale } = useLanguage();
  const [selected, setSelected] = useState("");
  const [company, setCompany] = useState("");
  const [showBooks, setShowBooks] = useState(false);
  const [companies, setCompanies] = useState<
    { id: string; name: string; currency: string }[]
  >([]);
  const [companyPage, setCompanyPage] = useState(1);
  const [hasMoreCompanies, setHasMoreCompanies] = useState(false);
  const [companyError, setCompanyError] = useState("");
  const [branchRevision, setBranchRevision] = useState(0);
  const [detail, setDetail] = useState<JournalDetail>();
  const [error, setError] = useState("");
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);
  const [revision, setRevision] = useState(0);

  function open(id: string) {
    setDetail(undefined);
    setError("");
    setPage(0);
    setSelected(id);
  }

  useEffect(() => {
    const closeOnBranchChange = () => {
      setSelected("");
      setDetail(undefined);
      setCompany("");
      setCompanies([]);
      setCompanyPage(1);
      setBranchRevision((value) => value + 1);
    };
    window.addEventListener("kriyopay:branch-change", closeOnBranchChange);
    return () =>
      window.removeEventListener("kriyopay:branch-change", closeOnBranchChange);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setCompanyError("");
    apiFetch(`/accounting/companies?page=${companyPage}&page_size=50`, {
      signal: controller.signal,
    })
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok || !Array.isArray(data.results))
          throw new Error(t("Could not load legal companies."));
        if (controller.signal.aborted) return;
        setCompanies((current) =>
          companyPage === 1 ? data.results : [...current, ...data.results],
        );
        setHasMoreCompanies(Boolean(data.next));
      })
      .catch((error: Error) => {
        if (!controller.signal.aborted) setCompanyError(error.message);
      });
    return () => controller.abort();
  }, [branchRevision, companyPage, t]);

  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    setDetail(undefined);
    setError("");
    apiFetch(
      `/accounting/journal/${selected}?page=${page + 1}&page_size=${pageSize}&company=${encodeURIComponent(company)}`,
      { signal: controller.signal },
    )
      .then(async (response) => {
        const body = await response.json().catch(() => null);
        if (!controller.signal.aborted) {
          if (!response.ok || !body?.entry)
            throw new Error(
              apiError(body, "Could not load this journal entry."),
            );
          setDetail(body);
        }
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [selected, page, pageSize, revision, company]);

  function displayDate(value: string) {
    return new Intl.DateTimeFormat(locale, {
      dateStyle: "medium",
      ...(value.length === 10 ? { timeZone: "UTC" } : {}),
    }).format(new Date(value));
  }

  return (
    <>
      <Stack spacing={1} sx={{ mb: 2 }}>
        <TextField
          select
          label={t("Legal company")}
          value={company}
          onChange={(event) => {
            setSelected("");
            setCompany(event.target.value);
          }}
        >
          <MenuItem value="">{t("All accessible branches")}</MenuItem>
          {companies.map((row) => (
            <MenuItem key={row.id} value={row.id}>
              {row.name} ({row.currency})
            </MenuItem>
          ))}
        </TextField>
        {hasMoreCompanies && (
          <Button onClick={() => setCompanyPage((value) => value + 1)}>
            {t("Load more legal companies")}
          </Button>
        )}
        {companyError && <Alert severity="error">{companyError}</Alert>}
      </Stack>
      {company && <CompanyJournalActivity key={company} company={company} />}
      {company && (
        <Button
          aria-expanded={showBooks}
          onClick={() => setShowBooks((value) => !value)}
        >
          Company chart and calendar
        </Button>
      )}
      {company && showBooks && (
        <CompanyBooksPanel key={company} company={company} />
      )}
      <WorkspaceRegister
        key={company}
        scopeQuery={company ? new URLSearchParams({ company }).toString() : ""}
        title="Accounting"
        description="Review your chart of accounts and journal entries."
        registers={[
          accounts,
          {
            ...journal,
            onOpenRecord: open,
            openRecordLabel: "Open journal entry",
          },
        ]}
      >
        <Drawer
          anchor="right"
          open={!!selected}
          onClose={() => setSelected("")}
          slotProps={{
            paper: {
              role: "dialog",
              "aria-modal": true,
              "aria-labelledby": "journal-entry-title",
              sx: { width: { xs: "100%", md: 720 }, p: { xs: 2, sm: 3 } },
            },
          }}
        >
          <div className="mb-4 flex items-start justify-between gap-2">
            <h2 className="text-xl font-semibold" id="journal-entry-title">
              {detail?.entry.number || t("Journal entry")}
            </h2>
            <IconButton
              onClick={() => setSelected("")}
              aria-label={t("Close details")}
            >
              <X size={20} />
            </IconButton>
          </div>
          <RegisterState
            loading={!detail && !error}
            error={error}
            empty={false}
            onRetry={() => setRevision((value) => value + 1)}
          >
            {detail && (
              <>
                <div className="flex flex-wrap items-center gap-3">
                  <StatusBadge
                    status={detail.entry.status}
                    tone={journalTones[detail.entry.status] || "neutral"}
                    label={t(
                      journal.filters?.find(
                        ([key]) => key === detail.entry.status,
                      )?.[1] || detail.entry.status,
                    )}
                  />
                  <span className="text-sm text-muted-foreground">
                    {displayDate(detail.entry.date)}
                  </span>
                </div>
                <p className="my-4 whitespace-pre-wrap break-words text-sm">
                  {detail.entry.description}
                </p>
                <dl className="mb-4 grid grid-cols-2 gap-3 border-y py-4 text-sm">
                  <div>
                    <dt className="text-muted-foreground">
                      {t("Posted currency")}
                    </dt>
                    <dd>{detail.entry.book_currency || t("Unrecorded")}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">
                      {t("Total debit")}
                    </dt>
                    <dd className="font-semibold tabular-nums">
                      {detail.entry.total_debit}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">
                      {t("Total credit")}
                    </dt>
                    <dd className="font-semibold tabular-nums">
                      {detail.entry.total_credit}
                    </dd>
                  </div>
                  {detail.entry.reference && (
                    <div>
                      <dt className="text-muted-foreground">
                        {t("Reference")}
                      </dt>
                      <dd className="break-words">{detail.entry.reference}</dd>
                    </div>
                  )}
                  {detail.entry.posted_at && (
                    <div>
                      <dt className="text-muted-foreground">
                        {t("Posted on")}
                      </dt>
                      <dd>{displayDate(detail.entry.posted_at)}</dd>
                    </div>
                  )}
                </dl>
                <div className="enterprise-panel overflow-hidden">
                  <div
                    className="overflow-x-auto"
                    tabIndex={0}
                    role="region"
                    aria-label={t("Journal lines")}
                  >
                    <table className="w-full text-left text-sm">
                      <thead className="bg-muted">
                        <tr>
                          <th className="p-3" scope="col">
                            {t("Account")}
                          </th>
                          <th className="p-3" scope="col">
                            {t("Description")}
                          </th>
                          <th className="p-3 text-right" scope="col">
                            {t("Debit")}
                          </th>
                          <th className="p-3 text-right" scope="col">
                            {t("Credit")}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.results.map((line) => (
                          <tr key={line.id} className="border-t">
                            <td className="min-w-32 p-3">
                              {[line.account_code, line.account_name]
                                .filter(Boolean)
                                .join(" · ") || "—"}
                            </td>
                            <td className="min-w-32 p-3">
                              {line.description || "—"}
                            </td>
                            <td className="whitespace-nowrap p-3 text-right tabular-nums">
                              {line.debit}
                            </td>
                            <td className="whitespace-nowrap p-3 text-right tabular-nums">
                              {line.credit}
                            </td>
                          </tr>
                        ))}
                        {!detail.results.length && (
                          <tr>
                            <td
                              colSpan={4}
                              className="p-3 text-muted-foreground"
                            >
                              {t("No journal lines")}
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                  <ListPagination
                    count={detail.count}
                    page={page}
                    pageSize={pageSize}
                    label={t("Journal line pagination")}
                    onPageChange={setPage}
                    onPageSizeChange={(size) => {
                      setPage(0);
                      setPageSize(size);
                    }}
                  />
                </div>
              </>
            )}
          </RegisterState>
        </Drawer>
      </WorkspaceRegister>
    </>
  );
}
