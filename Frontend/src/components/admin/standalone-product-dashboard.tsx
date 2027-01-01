"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Autocomplete, TextField } from "@mui/material";
import { ProviderMessage } from "@/components/provider-message";
import { useLanguage } from "@/components/language-provider";
import {
  UiAlert,
  UiButton,
  UiH1,
  UiH2,
  UiInput,
  UiLabel,
  UiSection,
  UiText,
} from "@/components/admin/admin-ui";
import { StandaloneProductPricing } from "@/components/admin/standalone-product-pricing";
import { apiFetch } from "@/lib/api";
import {
  StandalonePaymentHistory,
  type StandalonePayment,
} from "@/components/standalone-payment-history";
import {
  StandaloneOfflinePayment,
  type OfflineAssignment,
} from "@/components/admin/standalone-offline-payment";

type ClientOption = { id: string; name: string; workspace_key: string };

type Product = "healthcare" | "kriyocrm";
type Status =
  | "ONBOARDING"
  | "TRIAL"
  | "ACTIVE"
  | "PAST_DUE"
  | "GRACE_PERIOD"
  | "SUSPENDED"
  | "CANCELLED"
  | "EXPIRED";
type BillingCycle = "MONTHLY" | "QUARTERLY" | "SEMI_ANNUAL" | "ANNUAL";
type Plan = {
  code: string;
  name: string;
  active: boolean;
  monthly_price: number;
  quarterly_price: number;
  semi_annual_price: number;
  annual_price: number;
};
const cyclePriceFields = {
  MONTHLY: "monthly_price",
  QUARTERLY: "quarterly_price",
  SEMI_ANNUAL: "semi_annual_price",
  ANNUAL: "annual_price",
} as const;
type ProductSubscription = {
  id: string;
  status: Status;
  plan_code: string;
  plan_name: string;
  billing_cycle: string;
  currency: string;
  price_amount_paise: number | null;
  price_revision: number | null;
  mrr_paise: number;
  current_period_end: string | null;
  trial_ends_at: string | null;
};
type Company = {
  id: string;
  tenant_id: string;
  company_name: string;
  workspace_key: string;
  created_at: string;
  product_subscription: ProductSubscription;
  financial: {
    total_collected_paise: number;
    failed_payments: number;
    last_payment_date: string | null;
    paid_payments_count: number;
  };
};
type Dashboard = {
  results: Company[];
  page: number;
  pages: number;
  total: number;
  summary: {
    total_companies: number;
    active: number;
    trial: number;
    past_due: number;
    suspended: number;
    cancelled: number;
    onboarding: number;
    this_month_collected_paise: number;
    total_mrr_paise: number;
  };
};
type Payment = StandalonePayment;

const statuses: { value: Status | ""; label: string }[] = [
  { value: "", label: "All statuses" },
  { value: "ACTIVE", label: "Active" },
  { value: "TRIAL", label: "Trial" },
  { value: "ONBOARDING", label: "Awaiting payment" },
  { value: "PAST_DUE", label: "Past due" },
  { value: "GRACE_PERIOD", label: "Grace period" },
  { value: "SUSPENDED", label: "Suspended" },
  { value: "CANCELLED", label: "Cancelled" },
  { value: "EXPIRED", label: "Expired" },
];
const paymentStatusLabels: Record<string, string> = {
  CREATED: "Created",
  PENDING: "Pending",
  PAID: "Paid",
  FAILED: "Failed",
  PARTIALLY_REFUNDED: "Partially refunded",
  REFUNDED: "Refunded",
};
const billingCycleLabels: Record<string, string> = {
  MONTHLY: "Monthly",
  QUARTERLY: "Quarterly",
  SEMI_ANNUAL: "Semi-annual",
  ANNUAL: "Annual",
};
const statusLabel = (value: string) =>
  statuses.find((item) => item.value === value)?.label ??
  paymentStatusLabels[value] ??
  value;

const money = (paise: number | null | undefined, currency = "INR") =>
  paise == null
    ? "—"
    : new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency,
        minimumFractionDigits: paise % 100 ? 2 : 0,
        maximumFractionDigits: 2,
      }).format(paise / 100);

const date = (value: string | null) =>
  value ? new Date(value).toLocaleDateString("en-IN") : "—";

export function StandaloneProductDashboard({
  product,
  label,
  description,
}: {
  product: Product;
  label: string;
  description: string;
}) {
  const { t } = useLanguage();
  const [data, setData] = useState<Dashboard | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [pricingActive, setPricingActive] = useState(false);
  const [page, setPage] = useState(1);
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<Status | "">("");
  const [planFilter, setPlanFilter] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [clients, setClients] = useState<ClientOption[]>([]);
  const [clientQuery, setClientQuery] = useState("");
  const [selectedClient, setSelectedClient] = useState<ClientOption | null>(
    null,
  );
  const [clientsLoading, setClientsLoading] = useState(false);
  const [planCode, setPlanCode] = useState("");
  const [assignmentType, setAssignmentType] = useState<"paid" | "trial">(
    "paid",
  );
  const [billingCycle, setBillingCycle] = useState<BillingCycle>("MONTHLY");
  const [replaceExisting, setReplaceExisting] = useState(false);
  const [trialDays, setTrialDays] = useState("14");
  const [trialReason, setTrialReason] = useState("");
  const [selectedCompany, setSelectedCompany] = useState<Company | null>(null);
  const [payments, setPayments] = useState<Payment[] | null>(null);
  const [paymentAssignment, setPaymentAssignment] =
    useState<OfflineAssignment | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const activePlans = plans.filter((plan) => plan.active);
  const selectedPlan = activePlans.find((plan) => plan.code === planCode);
  const assignedPrice = selectedPlan?.[cyclePriceFields[billingCycle]] ?? 0;

  const load = useCallback(async () => {
    const params = new URLSearchParams({ page: String(page), page_size: "25" });
    if (search) params.set("q", search);
    if (status) params.set("status", status);
    if (planFilter) params.set("plan", planFilter);
    const response = await apiFetch(
      `/admin/analytics/products/${product}/dashboard?${params}`,
    );
    const body = await response.json();
    if (!response.ok)
      throw new Error(
        body.detail || body.error || `Could not load ${label} dashboard.`,
      );
    setData(body as Dashboard);
  }, [label, page, planFilter, product, search, status]);

  const loadPlans = useCallback(async () => {
    const response = await apiFetch(`/admin/products/${product}/pricing`);
    const body = await response.json();
    if (!response.ok)
      throw new Error(
        body.detail || body.error || `Could not load ${label} plans.`,
      );
    const nextPlans = (body.plans ?? []) as Plan[];
    setPricingActive(Boolean(body.active));
    setPlans(nextPlans);
    setPlanFilter((current) =>
      nextPlans.some((plan) => plan.code === current) ? current : "",
    );
    const nextActivePlans = nextPlans.filter((plan) => plan.active);
    setPlanCode((current) =>
      nextActivePlans.some((plan) => plan.code === current)
        ? current
        : (nextActivePlans[0]?.code ?? ""),
    );
  }, [label, product]);

  useEffect(() => {
    setLoading(true);
    void load()
      .catch((error) =>
        setMessage(
          error instanceof Error
            ? error.message
            : `Could not load ${label} dashboard.`,
        ),
      )
      .finally(() => setLoading(false));
  }, [label, load]);

  useEffect(() => {
    void loadPlans().catch((error) =>
      setMessage(
        error instanceof Error
          ? error.message
          : `Could not load ${label} plans.`,
      ),
    );
  }, [label, loadPlans]);

  useEffect(() => {
    if (!selectedPlan || selectedPlan[cyclePriceFields[billingCycle]] > 0)
      return;
    const available = (Object.keys(cyclePriceFields) as BillingCycle[]).find(
      (cycle) => selectedPlan[cyclePriceFields[cycle]] > 0,
    );
    if (available) setBillingCycle(available);
  }, [billingCycle, selectedPlan]);

  useEffect(() => {
    const tenant = new URLSearchParams(window.location.search).get("tenant");
    if (!tenant) return;
    const controller = new AbortController();
    void apiFetch(`/admin/companies/${encodeURIComponent(tenant)}`, {
      signal: controller.signal,
    })
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok)
          throw new Error(
            body.error || body.detail || "Could not load the selected client.",
          );
        if (!controller.signal.aborted) {
          const client = (body.tenant ?? body.company ?? body) as ClientOption;
          setSelectedClient(client);
          setTenantId(client.id);
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted) setMessage(error.message);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setClientsLoading(true);
      const params = new URLSearchParams({ q: clientQuery, page_size: "25" });
      void apiFetch(`/admin/companies?${params}`, { signal: controller.signal })
        .then(async (response) => {
          const body = await response.json();
          if (!response.ok)
            throw new Error(
              body.error || body.detail || "Could not search clients.",
            );
          if (!controller.signal.aborted) setClients(body.results ?? []);
        })
        .catch((error) => {
          if (!controller.signal.aborted) setMessage(error.message);
        })
        .finally(() => {
          if (!controller.signal.aborted) setClientsLoading(false);
        });
    }, 300);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [clientQuery]);

  async function assignProduct(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tenantId || !planCode || !pricingActive || busy) return;
    if (assignmentType === "paid" && assignedPrice <= 0) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await apiFetch(
        `/admin/companies/${encodeURIComponent(tenantId)}/products/${product}/${assignmentType === "paid" ? "assign" : "trial"}`,
        {
          method: "POST",
          body: JSON.stringify(
            assignmentType === "paid"
              ? {
                  plan_code: planCode,
                  billing_cycle: billingCycle,
                  replace_existing: replaceExisting,
                  reason: trialReason.trim(),
                }
              : {
                  plan_code: planCode,
                  trial_days: Number(trialDays),
                  reason: trialReason.trim(),
                },
          ),
        },
      );
      const body = await response.json();
      if (!response.ok)
        throw new Error(body.detail || body.error || JSON.stringify(body));
      setMessage(
        assignmentType === "paid"
          ? `${label} paid plan assigned through ${date(body.subscription.current_period_end)}. No payment was recorded.`
          : `${label} trial granted through ${date(body.trial_ends_at)}.`,
      );
      setTenantId("");
      setSelectedClient(null);
      setTrialReason("");
      setReplaceExisting(false);
      await load();
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : "Could not assign the product plan.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function loadPayments(company: Company) {
    setSelectedCompany(company);
    setPayments(null);
    setPaymentAssignment(null);
    setMessage("");
    try {
      const response = await apiFetch(
        `/admin/analytics/products/${product}/subscriptions/${company.product_subscription.id}/payments`,
      );
      const body = await response.json();
      if (!response.ok)
        throw new Error(
          body.detail || body.error || "Could not load payment history.",
        );
      setPayments(body.results as Payment[]);
      setPaymentAssignment(body.assignment ?? null);
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : "Could not load payment history.",
      );
    }
  }

  return (
    <div className="mx-auto w-full max-w-[1480px]">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <UiText className="text-[10px] font-bold uppercase tracking-[.15em] text-forest">
            {t("Standalone product administration")}
          </UiText>
          <UiH1 className="mt-1.5 text-3xl font-bold">{label} Dashboard</UiH1>
          <UiText className="mt-1.5 max-w-3xl text-sm leading-6 text-slate-500">
            {t(description)}
          </UiText>
        </div>
      </div>
      {message && (
        <UiAlert role="status" className="mt-4 text-sm">
          <ProviderMessage message={message} />
        </UiAlert>
      )}

      <div className="mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ["Companies", data?.summary.total_companies ?? 0],
          ["Active subscriptions", data?.summary.active ?? 0],
          ["Trials", data?.summary.trial ?? 0],
          ["Past due / grace", data?.summary.past_due ?? 0],
        ].map(([title, value]) => (
          <UiSection key={title} className="p-4">
            <p className="text-xs text-slate-500">{t(String(title))}</p>
            <p className="mt-1 text-2xl font-bold">{value}</p>
          </UiSection>
        ))}
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {[
          ["Monthly recurring revenue", money(data?.summary.total_mrr_paise)],
          [
            "Collected this month",
            money(data?.summary.this_month_collected_paise),
          ],
        ].map(([title, value]) => (
          <UiSection key={title} className="p-4">
            <p className="text-xs text-slate-500">{t(title)}</p>
            <p className="mt-1 text-2xl font-bold">{value}</p>
          </UiSection>
        ))}
      </div>

      <UiSection className="mt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <UiH2 className="text-lg font-bold">{t(`${label} subscribers`)}</UiH2>
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              setPage(1);
              setSearch(searchDraft.trim());
            }}
          >
            <UiLabel className="text-xs font-semibold">
              {t("Search company")}
              <UiInput
                value={searchDraft}
                onChange={(event) => setSearchDraft(event.target.value)}
                placeholder={t("Company or workspace")}
                className="mt-1 block min-h-10 min-w-56 rounded-lg border border-line px-3 text-sm font-normal"
              />
            </UiLabel>
            <label className="text-xs font-semibold">
              {t("Status")}
              <select
                value={status}
                onChange={(event) => {
                  setStatus(event.target.value as Status | "");
                  setPage(1);
                }}
                className="mt-1 block min-h-10 rounded-lg border border-line bg-white px-3 text-sm font-normal"
              >
                {statuses.map((item) => (
                  <option key={item.value} value={item.value}>
                    {t(item.label)}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-xs font-semibold">
              {t("Plan")}
              <select
                value={planFilter}
                onChange={(event) => {
                  setPlanFilter(event.target.value);
                  setPage(1);
                }}
                className="mt-1 block min-h-10 rounded-lg border border-line bg-white px-3 text-sm font-normal"
              >
                <option value="">{t("All plans")}</option>
                {plans.map((plan) => (
                  <option key={plan.code} value={plan.code}>
                    {plan.name}
                  </option>
                ))}
              </select>
            </label>
            <UiButton className="min-h-10 rounded-lg bg-forest px-4 py-2 text-sm font-semibold text-white">
              {t("Search")}
            </UiButton>
          </form>
        </div>
        {loading ? (
          <p role="status" className="mt-4 text-sm text-slate-500">
            {t("Loading subscriptions…")}
          </p>
        ) : data?.results.length ? (
          <>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[940px] text-left text-xs">
                <thead>
                  <tr className="border-b border-line text-slate-500">
                    {[
                      "Company",
                      "Plan",
                      "Status",
                      "Cycle",
                      "Price",
                      "MRR",
                      "Collected",
                      "Period end",
                      "",
                    ].map((heading) => (
                      <th
                        key={heading || "actions"}
                        className="px-2 py-3 font-semibold"
                      >
                        {t(heading)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.results.map((company) => (
                    <tr
                      key={company.product_subscription.id}
                      className="border-b border-line last:border-0"
                    >
                      <td className="px-2 py-3">
                        <strong className="block">
                          {company.company_name}
                        </strong>
                        <span className="text-slate-500">
                          {company.workspace_key}
                        </span>
                      </td>
                      <td className="px-2 py-3">
                        {company.product_subscription.plan_name ||
                          company.product_subscription.plan_code ||
                          "—"}
                      </td>
                      <td className="px-2 py-3">
                        <span className="rounded-md bg-slate-100 px-2 py-1">
                          {t(statusLabel(company.product_subscription.status))}
                        </span>
                      </td>
                      <td className="px-2 py-3">
                        {t(
                          billingCycleLabels[
                            company.product_subscription.billing_cycle
                          ] ?? company.product_subscription.billing_cycle,
                        )}
                      </td>
                      <td className="px-2 py-3">
                        {money(
                          company.product_subscription.price_amount_paise,
                          company.product_subscription.currency,
                        )}
                      </td>
                      <td className="px-2 py-3">
                        {money(
                          company.product_subscription.mrr_paise,
                          company.product_subscription.currency,
                        )}
                      </td>
                      <td className="px-2 py-3">
                        {money(
                          company.financial.total_collected_paise,
                          company.product_subscription.currency,
                        )}
                      </td>
                      <td className="px-2 py-3">
                        {date(company.product_subscription.current_period_end)}
                      </td>
                      <td className="px-2 py-3">
                        <button
                          type="button"
                          className="font-semibold text-forest underline"
                          onClick={() => void loadPayments(company)}
                        >
                          {t("Payments")}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex items-center justify-between text-xs">
              <span>
                {t(
                  "Showing page {value1} of {value2} · {value3} subscriptions",
                  {
                    value1: data.page,
                    value2: data.pages,
                    value3: data.total,
                  },
                )}
              </span>
              <div className="flex gap-2">
                <UiButton
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((current) => current - 1)}
                  className="rounded border border-line px-3 py-1.5 disabled:opacity-50"
                >
                  {t("Previous")}
                </UiButton>
                <UiButton
                  type="button"
                  disabled={page >= data.pages}
                  onClick={() => setPage((current) => current + 1)}
                  className="rounded border border-line px-3 py-1.5 disabled:opacity-50"
                >
                  {t("Next")}
                </UiButton>
              </div>
            </div>
          </>
        ) : (
          <p className="mt-4 text-sm text-slate-500">
            {t("No standalone product subscriptions match these filters.")}
          </p>
        )}
      </UiSection>

      {selectedCompany && (
        <UiSection className="mt-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <UiH2 className="text-lg font-bold">
              {t("Payment history")} · {selectedCompany.company_name}
            </UiH2>
            <UiButton
              type="button"
              onClick={() => {
                setSelectedCompany(null);
                setPayments(null);
              }}
              className="rounded border border-line px-3 py-1.5 text-xs"
            >
              {t("Close")}
            </UiButton>
          </div>
          {payments ? (
            <StandalonePaymentHistory payments={payments} label={label} />
          ) : (
            <p role="status" className="mt-3 text-sm text-slate-500">
              {t("Loading payments…")}
            </p>
          )}
          {payments && paymentAssignment && (
            <StandaloneOfflinePayment
              key={`${paymentAssignment.id}-${paymentAssignment.remaining_paise}`}
              product={product}
              label={label}
              subscriptionId={selectedCompany.product_subscription.id}
              assignment={paymentAssignment}
              onRecorded={async () => {
                await loadPayments(selectedCompany);
                await load();
                setMessage(`${label} offline payment recorded.`);
              }}
            />
          )}
          {payments && !paymentAssignment && (
            <p className="mt-3 text-xs text-slate-500">
              {t(
                "Offline recording is available for an unchanged paid plan assigned by Super Admin.",
              )}
            </p>
          )}
        </UiSection>
      )}

      <UiSection className="mt-6">
        <UiH2 className="text-lg font-bold">{t("Assign a product plan")}</UiH2>
        <UiText className="mt-1 text-xs text-slate-500">
          {t(
            "Assign a paid plan or trial to a client. Feature access follows the selected plan and every assignment is audit logged.",
          )}
        </UiText>
        <form
          onSubmit={(event) => void assignProduct(event)}
          className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4"
        >
          <Autocomplete<ClientOption>
            options={clients}
            value={selectedClient}
            loading={clientsLoading}
            disabled={busy}
            filterOptions={(options) => options}
            getOptionLabel={(client) =>
              `${client.name} · ${client.workspace_key}`
            }
            isOptionEqualToValue={(option, value) => option.id === value.id}
            onInputChange={(_, value, reason) => {
              if (reason === "input" || reason === "clear")
                setClientQuery(value);
            }}
            onChange={(_, client) => {
              setSelectedClient(client);
              setTenantId(client?.id ?? "");
              setReplaceExisting(false);
            }}
            renderInput={(params) => (
              <TextField
                {...params}
                required
                label={t("Client company")}
                placeholder={t("Search company or workspace")}
                size="small"
              />
            )}
          />
          <label className="text-xs font-semibold">
            {t("Assignment type")}
            <select
              aria-label={t("Assignment type")}
              value={assignmentType}
              disabled={busy}
              onChange={(event) => {
                setAssignmentType(event.target.value as "paid" | "trial");
                setReplaceExisting(false);
              }}
              className="mt-1.5 block min-h-10 w-full rounded-lg border border-line bg-white px-3 text-sm font-normal"
            >
              <option value="paid">{t("Paid plan")}</option>
              <option value="trial">{t("Trial")}</option>
            </select>
          </label>
          <label className="text-xs font-semibold">
            {t("Plan")}
            <select
              required
              aria-label={t("Assignment plan")}
              disabled={busy}
              value={planCode}
              onChange={(event) => {
                setPlanCode(event.target.value);
                setReplaceExisting(false);
              }}
              className="mt-1.5 block min-h-10 w-full rounded-lg border border-line bg-white px-3 text-sm font-normal"
            >
              {activePlans.map((plan) => (
                <option key={plan.code} value={plan.code}>
                  {plan.name}
                </option>
              ))}
            </select>
          </label>
          {assignmentType === "paid" ? (
            <label className="text-xs font-semibold">
              {t("Billing cycle")}
              <select
                aria-label={t("Assignment billing cycle")}
                required
                disabled={busy}
                value={billingCycle}
                onChange={(event) =>
                  setBillingCycle(event.target.value as BillingCycle)
                }
                className="mt-1.5 block min-h-10 w-full rounded-lg border border-line bg-white px-3 text-sm font-normal"
              >
                {(Object.keys(cyclePriceFields) as BillingCycle[]).map(
                  (cycle) => {
                    const amount = selectedPlan?.[cyclePriceFields[cycle]] ?? 0;
                    return (
                      <option key={cycle} value={cycle} disabled={amount <= 0}>
                        {t(billingCycleLabels[cycle])} ·{" "}
                        {amount > 0 ? money(amount) : t("Unavailable")}
                      </option>
                    );
                  },
                )}
              </select>
            </label>
          ) : (
            <UiLabel className="text-xs font-semibold">
              {t("Trial days")}
              <UiInput
                required
                type="number"
                min="1"
                max="365"
                value={trialDays}
                onChange={(event) => setTrialDays(event.target.value)}
                className="mt-1.5 min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal"
              />
            </UiLabel>
          )}
          <UiLabel
            htmlFor={`${product}-grant-reason`}
            className="text-xs font-semibold"
          >
            {t(
              assignmentType === "paid" ? "Assignment reason" : "Grant reason",
            )}
            <UiInput
              id={`${product}-grant-reason`}
              aria-label={t(
                assignmentType === "paid"
                  ? "Assignment reason"
                  : "Grant reason",
              )}
              disabled={busy}
              required
              minLength={8}
              maxLength={500}
              value={trialReason}
              onChange={(event) => setTrialReason(event.target.value)}
              className="mt-1.5 min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal"
            />
          </UiLabel>
          {assignmentType === "paid" && (
            <div className="space-y-2 text-xs sm:col-span-2 xl:col-span-4">
              <p>
                {t(
                  "Starts immediately for one billing cycle at the configured plan price. This activates access without recording a payment or receipt.",
                )}
              </p>
              <label className="flex items-start gap-2">
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={replaceExisting}
                  onChange={(event) => setReplaceExisting(event.target.checked)}
                />
                {t(
                  "Replace existing paid access and start a new period immediately (remaining time will be replaced).",
                )}
              </label>
            </div>
          )}
          <UiButton
            disabled={
              busy ||
              !tenantId ||
              !pricingActive ||
              activePlans.length === 0 ||
              (assignmentType === "paid" && assignedPrice <= 0)
            }
            className="rounded-lg bg-forest px-4 py-2.5 text-sm font-semibold text-white sm:col-span-2 xl:col-span-4"
          >
            {busy
              ? t("Assigning…")
              : t(
                  assignmentType === "paid"
                    ? "Assign paid plan"
                    : "Grant audited product trial",
                )}
          </UiButton>
          {(!pricingActive || activePlans.length === 0) && (
            <p className="text-xs text-amber-800">
              Enable standalone pricing and save an active product plan before
              granting trials.
            </p>
          )}
        </form>
      </UiSection>

      <StandaloneProductPricing
        product={product}
        label={label}
        onSaved={() => {
          void loadPlans().catch((error) =>
            setMessage(
              error instanceof Error
                ? error.message
                : `Could not load ${label} plans.`,
            ),
          );
        }}
      />
    </div>
  );
}
