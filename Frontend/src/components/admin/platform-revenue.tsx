"use client";
import { useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
type Currency = {
  currency: string;
  cash_collected_minor_units: number;
  processed_refunds_minor_units: number;
  net_cash_minor_units: number | null;
  undated_processed_refunds: number;
  mrr_minor_units: number | null;
  arr_minor_units: number | null;
  unpaid_invoice_face_value_minor_units: number;
  unpriced_active_contracts: number;
};
type Report = {
  results: Currency[];
  cash_period: { start: string; end: string };
  recurring_revenue_as_of: string;
  mrr_by_plan: {
    plan_name: string;
    currency: string;
    mrr_minor_units: number;
  }[];
  revenue_by_industry: {
    tenant__settings__industry: string | null;
    currency: string;
    amount_minor_units: number;
  }[];
};
export function PlatformRevenue() {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("billing.read");
  const [draft, setDraft] = useState({
      start: "",
      end: "",
      industry: "",
      organization: "",
      plan: "",
    }),
    [query, setQuery] = useState("");
  const [report, setReport] = useState<Report | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    setError("");
    setReport(null);
    apiFetch(`/platform/reports/revenue?${query}`, {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
        return data;
      })
      .then((data) => {
        if (!controller.signal.aborted) setReport(data);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [query, canRead]);
  if (!canRead)
    return (
      <Alert severity="warning">
        Billing analytics permission is required.
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Revenue reports and analytics</Typography>
      <Alert severity="info">
        All amounts are minor units, grouped by recorded currency. Date filters
        apply to verified cash receipts. MRR and ARR reflect current active
        contract terms. Unpriced contracts produce unavailable totals instead of
        invented revenue. Historical churn and conversion rates require
        additional event history.
      </Alert>
      <Stack
        component="form"
        spacing={2}
        onSubmit={(event) => {
          event.preventDefault();
          setQuery(
            new URLSearchParams(
              Object.entries(draft).filter(([, value]) => !!value),
            ).toString(),
          );
        }}
      >
        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: { xs: "1fr", md: "repeat(3, 1fr)" },
            gap: 2,
          }}
        >
          {Object.entries(draft).map(([key, value]) => (
            <TextField
              key={key}
              label={
                key === "start"
                  ? "Cash period start"
                  : key === "end"
                    ? "Cash period end"
                    : key.replaceAll("_", " ")
              }
              type={key === "start" || key === "end" ? "date" : "text"}
              slotProps={{ inputLabel: { shrink: true } }}
              value={value}
              onChange={(event) =>
                setDraft((previous) => ({
                  ...previous,
                  [key]: event.target.value,
                }))
              }
            />
          ))}
        </Box>
        <Button type="submit">Apply revenue filters</Button>
      </Stack>
      {error && <Alert severity="error">{error}</Alert>}
      {report && (
        <>
          <Typography>
            Cash period {report.cash_period.start} to {report.cash_period.end}.
            Recurring revenue observed {report.recurring_revenue_as_of}.
          </Typography>
          {!report.results.length && (
            <Typography>No revenue records match these filters.</Typography>
          )}
          {report.results.map((row) => (
            <Paper key={row.currency} sx={{ p: 3 }}>
              <Typography variant="h5">{row.currency}</Typography>
              <Typography>
                Gross cash collected: {row.cash_collected_minor_units}
              </Typography>
              <Typography>
                Processed refunds: {row.processed_refunds_minor_units} · Net
                cash: {row.net_cash_minor_units ?? "Unavailable"}
              </Typography>
              {row.undated_processed_refunds > 0 && (
                <Alert severity="warning">
                  {row.undated_processed_refunds} processed refunds have no
                  processing date; period net cash cannot be established.
                </Alert>
              )}
              <Typography>
                MRR: {row.mrr_minor_units ?? "Unavailable"} · ARR:{" "}
                {row.arr_minor_units ?? "Unavailable"}
              </Typography>
              <Typography>
                Unpaid invoice face value:{" "}
                {row.unpaid_invoice_face_value_minor_units}
              </Typography>
              {row.unpriced_active_contracts > 0 && (
                <Alert severity="warning">
                  {row.unpriced_active_contracts} active contracts have no price
                  snapshot.
                </Alert>
              )}
              <Typography sx={{ mt: 2 }}>
                Current MRR by plan (minor units)
              </Typography>
              <ResponsiveContainer width="100%" height={230}>
                <BarChart
                  data={report.mrr_by_plan.filter(
                    (plan) => plan.currency === row.currency,
                  )}
                >
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="plan_name" />
                  <YAxis />
                  <Tooltip />
                  <Bar dataKey="mrr_minor_units" fill="#2563eb" />
                </BarChart>
              </ResponsiveContainer>
              {report.mrr_by_plan
                .filter((plan) => plan.currency === row.currency)
                .map((plan, index) => (
                  <Typography
                    key={`${plan.plan_name}-${index}`}
                    variant="body2"
                  >
                    {plan.plan_name}: {plan.mrr_minor_units}
                  </Typography>
                ))}
            </Paper>
          ))}
          <Typography variant="h6">Cash receipts by industry</Typography>
          {report.revenue_by_industry.map((row, index) => (
            <Typography key={index}>
              {row.tenant__settings__industry || "Unspecified"} · {row.currency}{" "}
              {row.amount_minor_units} minor units
            </Typography>
          ))}
        </>
      )}
    </Stack>
  );
}
