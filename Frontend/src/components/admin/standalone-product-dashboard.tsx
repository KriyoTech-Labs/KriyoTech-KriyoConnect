"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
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
type Plan = { code: string; name: string; active: boolean };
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
type Payment = {
  id: string;
  amount_paise: number;
  currency: string;
  status: string;
  payment_method: string;
  billing_cycle: string;
  plan_name: string;
  created_at: string;
  paid_at: string | null;
  failure_reason: string;
  razorpay_payment_id: string;
  offline_reference: string;
};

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
        maximumFractionDigits: 0,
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
  const [page, setPage] = useState(1);
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<Status | "">("");
  const [planFilter, setPlanFilter] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [planCode, setPlanCode] = useState("");
  const [trialDays, setTrialDays] = useState("14");
  const [trialReason, setTrialReason] = useState("");
  const [selectedCompany, setSelectedCompany] = useState<Company | null>(null);
  const [payments, setPayments] = useState<Payment[] | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const activePlans = plans.filter((plan) => plan.active);

  const load = useCallback(async () => {
    const params = new URLSearchParams({ page: String(page), page_size: "25" });
    if (search) params.set("q", search);
    if (status) params.set("status", status);
    if (planFilter) params.set("plan", planFilter);
    const response = await apiFetch(`/admin/analytics/products/${product}/dashboard?${params}`);
    const body = await response.json();
    if (!response.ok)
      throw new Error(body.detail || body.error || `Could not load ${label} dashboard.`);
    setData(body as Dashboard);
  }, [label, page, planFilter, product, search, status]);

  const loadPlans = useCallback(async () => {
    const response = await apiFetch(`/admin/products/${product}/pricing`);
    const body = await response.json();
    if (!response.ok)
      throw new Error(body.detail || body.error || `Could not load ${label} plans.`);
    const nextPlans = (body.plans ?? []) as Plan[];
    setPlans(nextPlans);
    setPlanFilter((current) =>
      nextPlans.some((plan) => plan.code === current) ? current : "",
    );
    const nextActivePlans = nextPlans.filter((plan) => plan.active);
    setPlanCode((current) =>
      nextActivePlans.some((plan) => plan.code === current)
        ? current
        : nextActivePlans[0]?.code ?? "",
    );
  }, [label, product]);

  useEffect(() => {
    setLoading(true);
    void load()
      .catch((error) => setMessage(error instanceof Error ? error.message : `Could not load ${label} dashboard.`))
      .finally(() => setLoading(false));
  }, [label, load]);

  useEffect(() => {
    void loadPlans().catch((error) =>
      setMessage(error instanceof Error ? error.message : `Could not load ${label} plans.`),
    );
  }, [label, loadPlans]);

  async function grantTrial(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      const response = await apiFetch(
        `/admin/companies/${encodeURIComponent(tenantId)}/products/${product}/trial`,
        {
          method: "POST",
          body: JSON.stringify({
            plan_code: planCode,
            trial_days: Number(trialDays),
            reason: trialReason.trim(),
          }),
        },
      );
      const body = await response.json();
      if (!response.ok)
        throw new Error(body.detail || body.error || "Could not grant the product trial.");
      setMessage(`${label} trial granted through ${date(body.trial_ends_at)}.`);
      setTenantId("");
      setTrialReason("");
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not grant the product trial.");
    } finally {
      setBusy(false);
    }
  }

  async function loadPayments(company: Company) {
    setSelectedCompany(company);
    setPayments(null);
    setMessage("");
    try {
      const response = await apiFetch(
        `/admin/analytics/products/${product}/subscriptions/${company.product_subscription.id}/payments`,
      );
      const body = await response.json();
      if (!response.ok)
        throw new Error(body.detail || body.error || "Could not load payment history.");
      setPayments(body.results as Payment[]);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not load payment history.");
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
          ["Collected this month", money(data?.summary.this_month_collected_paise)],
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
                  <option key={item.value} value={item.value}>{t(item.label)}</option>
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
                  <option key={plan.code} value={plan.code}>{plan.name}</option>
                ))}
              </select>
            </label>
            <UiButton className="min-h-10 rounded-lg bg-forest px-4 py-2 text-sm font-semibold text-white">
              {t("Search")}
            </UiButton>
          </form>
        </div>
        {loading ? (
          <p role="status" className="mt-4 text-sm text-slate-500">{t("Loading subscriptions…")}</p>
        ) : data?.results.length ? (
          <>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[940px] text-left text-xs">
                <thead>
                  <tr className="border-b border-line text-slate-500">
                    {["Company", "Plan", "Status", "Cycle", "Price", "MRR", "Collected", "Period end", ""].map((heading) => (
                      <th key={heading || "actions"} className="px-2 py-3 font-semibold">{t(heading)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.results.map((company) => (
                    <tr key={company.product_subscription.id} className="border-b border-line last:border-0">
                      <td className="px-2 py-3">
                        <strong className="block">{company.company_name}</strong>
                        <span className="text-slate-500">{company.workspace_key}</span>
                      </td>
                      <td className="px-2 py-3">{company.product_subscription.plan_name || company.product_subscription.plan_code || "—"}</td>
                      <td className="px-2 py-3">
                        <span className="rounded-md bg-slate-100 px-2 py-1">{t(statusLabel(company.product_subscription.status))}</span>
                      </td>
                      <td className="px-2 py-3">{t(billingCycleLabels[company.product_subscription.billing_cycle] ?? company.product_subscription.billing_cycle)}</td>
                      <td className="px-2 py-3">{money(company.product_subscription.price_amount_paise, company.product_subscription.currency)}</td>
                      <td className="px-2 py-3">{money(company.product_subscription.mrr_paise, company.product_subscription.currency)}</td>
                      <td className="px-2 py-3">{money(company.financial.total_collected_paise, company.product_subscription.currency)}</td>
                      <td className="px-2 py-3">{date(company.product_subscription.current_period_end)}</td>
                      <td className="px-2 py-3">
                        <button type="button" className="font-semibold text-forest underline" onClick={() => void loadPayments(company)}>
                          {t("Payments")}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex items-center justify-between text-xs">
              <span>{t("Showing page {value1} of {value2} · {value3} subscriptions", {
                value1: data.page,
                value2: data.pages,
                value3: data.total,
              })}</span>
              <div className="flex gap-2">
                <UiButton type="button" disabled={page <= 1} onClick={() => setPage((current) => current - 1)} className="rounded border border-line px-3 py-1.5 disabled:opacity-50">
                  {t("Previous")}
                </UiButton>
                <UiButton type="button" disabled={page >= data.pages} onClick={() => setPage((current) => current + 1)} className="rounded border border-line px-3 py-1.5 disabled:opacity-50">
                  {t("Next")}
                </UiButton>
              </div>
            </div>
          </>
        ) : (
          <p className="mt-4 text-sm text-slate-500">{t("No standalone product subscriptions match these filters.")}</p>
        )}
      </UiSection>

      {selectedCompany && (
        <UiSection className="mt-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <UiH2 className="text-lg font-bold">
              {t("Payment history")} · {selectedCompany.company_name}
            </UiH2>
            <UiButton type="button" onClick={() => { setSelectedCompany(null); setPayments(null); }} className="rounded border border-line px-3 py-1.5 text-xs">
              {t("Close")}
            </UiButton>
          </div>
          {payments ? payments.length ? (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead><tr className="border-b border-line text-slate-500">
                  {["Date", "Plan", "Cycle", "Status", "Amount", "Reference"].map((heading) => <th key={heading} className="px-2 py-2">{t(heading)}</th>)}
                </tr></thead>
                <tbody>{payments.map((payment) => (
                  <tr key={payment.id} className="border-b border-line last:border-0">
                    <td className="px-2 py-2">{date(payment.paid_at ?? payment.created_at)}</td>
                    <td className="px-2 py-2">{payment.plan_name || "—"}</td>
                    <td className="px-2 py-2">{t(billingCycleLabels[payment.billing_cycle] ?? payment.billing_cycle)}</td>
                    <td className="px-2 py-2">{t(statusLabel(payment.status))}</td>
                    <td className="px-2 py-2">{money(payment.amount_paise, payment.currency)}</td>
                    <td className="px-2 py-2">
                      {payment.razorpay_payment_id || payment.offline_reference || payment.payment_method || payment.failure_reason || "—"}
                    </td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : <p className="mt-3 text-sm text-slate-500">{t("No payments recorded.")}</p> : (
            <p role="status" className="mt-3 text-sm text-slate-500">{t("Loading payments…")}</p>
          )}
        </UiSection>
      )}

      <UiSection className="mt-6">
        <UiH2 className="text-lg font-bold">{t("Grant a product trial")}</UiH2>
        <UiText className="mt-1 text-xs text-slate-500">
          {t("Trial access follows the selected product plan and is recorded in the administrative audit log.")}
        </UiText>
        <form onSubmit={(event) => void grantTrial(event)} className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <UiLabel className="text-xs font-semibold">
            {t("Workspace ID")}
            <UiInput required value={tenantId} onChange={(event) => setTenantId(event.target.value)} placeholder={t("Workspace UUID")} className="mt-1.5 min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal" />
          </UiLabel>
          <label className="text-xs font-semibold">
            {t("Plan")}
            <select required value={planCode} onChange={(event) => setPlanCode(event.target.value)} className="mt-1.5 block min-h-10 w-full rounded-lg border border-line bg-white px-3 text-sm font-normal">
              {activePlans.map((plan) => <option key={plan.code} value={plan.code}>{plan.name}</option>)}
            </select>
          </label>
          <UiLabel className="text-xs font-semibold">
            {t("Trial days")}
            <UiInput required type="number" min="1" max="365" value={trialDays} onChange={(event) => setTrialDays(event.target.value)} className="mt-1.5 min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal" />
          </UiLabel>
          <UiLabel className="text-xs font-semibold">
            {t("Grant reason")}
            <UiInput required minLength={8} maxLength={500} value={trialReason} onChange={(event) => setTrialReason(event.target.value)} className="mt-1.5 min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal" />
          </UiLabel>
          <UiButton disabled={busy || activePlans.length === 0} className="rounded-lg bg-forest px-4 py-2.5 text-sm font-semibold text-white sm:col-span-2 xl:col-span-4">
            {busy ? t("Granting…") : t("Grant audited product trial")}
          </UiButton>
          {activePlans.length === 0 && <p className="text-xs text-amber-800">Save an active product plan before granting trials.</p>}
        </form>
      </UiSection>

      <StandaloneProductPricing
        product={product}
        label={label}
        onSaved={() => {
          void loadPlans().catch((error) =>
            setMessage(error instanceof Error ? error.message : `Could not load ${label} plans.`),
          );
        }}
      />
    </div>
  );
}
