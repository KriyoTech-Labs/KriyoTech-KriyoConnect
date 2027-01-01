"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
  Stack,
  Typography,
} from "@mui/material";
import { MainCard } from "@/mantis";
import { useLanguage } from "@/components/language-provider";
import { apiFetch } from "@/lib/api";
import {
  StandalonePaymentHistory,
  type StandalonePayment,
} from "@/components/standalone-payment-history";
import { loadRazorpay } from "@/lib/razorpay-checkout";

type Product = "healthcare" | "kriyocrm";
type BillingCycle = "MONTHLY" | "QUARTERLY" | "SEMI_ANNUAL" | "ANNUAL";
type PriceField =
  "monthly_price" | "quarterly_price" | "semi_annual_price" | "annual_price";
type Plan = {
  code: string;
  name: string;
  description: string;
  active: boolean;
  included_features: string[];
  monthly_price: number;
  quarterly_price: number;
  semi_annual_price: number;
  annual_price: number;
};
type ProductBilling = {
  payments?: StandalonePayment[];
  enabled: boolean;
  subscription: {
    status: string;
    plan_code: string;
    plan_name: string;
    billing_cycle: BillingCycle;
    currency: string;
    price_amount_paise: number | null;
    current_period_end: string | null;
    trial_ends_at: string | null;
  } | null;
  price: {
    active: boolean;
    currency: string;
    features: { key: string; name: string; description: string }[];
  } | null;
  plans: Plan[];
  gateway_configured: boolean;
};

const cycles: { value: BillingCycle; label: string; field: PriceField }[] = [
  { value: "MONTHLY", label: "Monthly", field: "monthly_price" },
  {
    value: "QUARTERLY",
    label: "Quarterly (3 months)",
    field: "quarterly_price",
  },
  {
    value: "SEMI_ANNUAL",
    label: "Semi-annual (6 months)",
    field: "semi_annual_price",
  },
  { value: "ANNUAL", label: "Annual (12 months)", field: "annual_price" },
];

const money = (paise: number | null | undefined, currency = "INR") =>
  paise == null
    ? "—"
    : new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency,
        minimumFractionDigits: paise % 100 ? 2 : 0,
        maximumFractionDigits: 2,
      }).format(paise / 100);

export function StandaloneProductCheckout({
  product,
  label,
}: {
  product: Product;
  label: string;
}) {
  const { t } = useLanguage();
  const [data, setData] = useState<ProductBilling | null>(null);
  const [planCode, setPlanCode] = useState("");
  const [cycle, setCycle] = useState<BillingCycle>("MONTHLY");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const response = await apiFetch(`/standalone-products/${product}/billing`);
    const body = await response.json();
    if (!response.ok)
      throw new Error(
        body.detail || body.error || `Could not load ${label} billing.`,
      );
    const next = body as ProductBilling;
    setData(next);
    setPlanCode((current) =>
      next.plans.some((plan) => plan.code === current)
        ? current
        : (next.plans.find((plan) => plan.code === next.subscription?.plan_code)
            ?.code ??
          next.plans[0]?.code ??
          ""),
    );
  }, [label, product]);

  useEffect(() => {
    void load()
      .catch((error) =>
        setMessage(
          error instanceof Error
            ? error.message
            : `Could not load ${label} billing.`,
        ),
      )
      .finally(() => setLoading(false));
  }, [label, load]);

  const selectedPlan = data?.plans.find((plan) => plan.code === planCode);
  const selectedCycle = cycles.find((item) => item.value === cycle);
  const amount =
    selectedPlan && selectedCycle ? selectedPlan[selectedCycle.field] : 0;
  const featureNames = new Map(
    (data?.price?.features ?? []).map((feature) => [feature.key, feature.name]),
  );

  async function checkout() {
    if (!selectedPlan || busy) return;
    setBusy(true);
    setMessage("");
    try {
      await loadRazorpay();
      const orderResponse = await apiFetch(
        `/standalone-products/${product}/billing/create-order`,
        {
          method: "POST",
          body: JSON.stringify({ plan_code: planCode, billing_cycle: cycle }),
        },
      );
      const order = await orderResponse.json();
      if (!orderResponse.ok)
        throw new Error(
          order.error ||
            order.detail ||
            "Could not create product payment order.",
        );
      if (!window.Razorpay)
        throw new Error(
          "Razorpay Checkout did not load. Retry after checking your network.",
        );
      const widget = new window.Razorpay({
        key: order.key_id,
        amount: order.amount,
        currency: order.currency,
        name: "KriyoConnect",
        description: `${label} · ${cycle.toLowerCase()}`,
        order_id: order.order_id,
        theme: { color: "#16734A" },
        modal: { ondismiss: () => setBusy(false) },
        handler: async (result) => {
          try {
            setMessage("Payment received. Verifying with Razorpay…");
            const verify = await apiFetch(
              `/standalone-products/${product}/billing/verify-payment`,
              {
                method: "POST",
                body: JSON.stringify(result),
              },
            );
            const confirmation = await verify.json();
            if (!verify.ok)
              throw new Error(
                confirmation.error ||
                  confirmation.detail ||
                  "Payment remains pending verification.",
              );
            setMessage(
              `${label} payment verified. Your subscription is active.`,
            );
            await load();
          } catch (error) {
            setMessage(
              error instanceof Error
                ? error.message
                : "Payment verification is pending.",
            );
          } finally {
            setBusy(false);
          }
        },
      });
      widget.open();
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : `Unable to start ${label} checkout.`,
      );
      setBusy(false);
    }
  }

  return (
    <MainCard variant="outlined" className="mt-5 p-5">
      <Box className="flex flex-wrap items-start justify-between gap-4">
        <Box>
          <Typography variant="h6" className="font-bold">
            {label}
          </Typography>
          <Typography variant="caption" className="mt-1 block text-slate-500">
            {t(
              "Standalone product subscription, separate from your KriyoConnect plan.",
            )}
          </Typography>
          {data?.subscription && (
            <Typography variant="body2" className="mt-2">
              {t(data.subscription.status)} ·{" "}
              {t(data.subscription.billing_cycle)}
              {data.subscription.plan_name
                ? ` · ${data.subscription.plan_name}`
                : ""}
            </Typography>
          )}
          {data?.subscription?.current_period_end && (
            <Typography variant="caption" className="mt-1 block text-slate-500">
              {t("Current period ends")}{" "}
              {new Date(
                data.subscription.current_period_end,
              ).toLocaleDateString("en-IN")}
            </Typography>
          )}
          {data?.subscription?.trial_ends_at && (
            <Typography variant="caption" className="mt-1 block text-slate-500">
              {t("Trial ends")}{" "}
              {new Date(data.subscription.trial_ends_at).toLocaleDateString(
                "en-IN",
              )}
            </Typography>
          )}
        </Box>
        {data?.enabled && (
          <Button
            component="a"
            href={product === "healthcare" ? "/healthcare" : "/crm"}
            variant="outlined"
          >
            {t("Open product")}
          </Button>
        )}
      </Box>

      {message && (
        <Alert severity="info" role="status" className="mt-3">
          {message}
        </Alert>
      )}
      {loading ? (
        <Stack
          direction="row"
          sx={{ alignItems: "center", gap: 1 }}
          className="mt-4"
        >
          <CircularProgress size={16} />
          <Typography variant="caption">
            {t("Loading product plans…")}
          </Typography>
        </Stack>
      ) : data && data.plans.length > 0 ? (
        <Stack
          direction={{ xs: "column", xl: "row" }}
          sx={{ gap: 2, alignItems: { xs: "stretch", xl: "flex-end" } }}
          className="mt-4"
        >
          <FormControl size="small" sx={{ minWidth: 210 }}>
            <InputLabel id={`${product}-plan-label`}>
              {t("Product plan")}
            </InputLabel>
            <Select
              labelId={`${product}-plan-label`}
              label={t("Product plan")}
              value={planCode}
              onChange={(event) => setPlanCode(event.target.value)}
            >
              {data.plans.map((plan) => (
                <MenuItem key={plan.code} value={plan.code}>
                  {plan.name}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <FormControl size="small" sx={{ minWidth: 205 }}>
            <InputLabel id={`${product}-cycle-label`}>
              {t("Billing cycle")}
            </InputLabel>
            <Select
              labelId={`${product}-cycle-label`}
              label={t("Billing cycle")}
              value={cycle}
              onChange={(event) => setCycle(event.target.value as BillingCycle)}
            >
              {cycles.map((item) => (
                <MenuItem key={item.value} value={item.value}>
                  {t(item.label)} ·{" "}
                  {money(selectedPlan?.[item.field], data.price?.currency)}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <Button
            variant="contained"
            disabled={
              !data.price?.active ||
              !data.gateway_configured ||
              !selectedPlan ||
              amount <= 0 ||
              busy
            }
            onClick={() => void checkout()}
          >
            {busy
              ? t("Waiting for verification…")
              : data.enabled
                ? t("Renew / change plan")
                : t("Subscribe")}
          </Button>
          {selectedPlan && (
            <Box className="min-w-48 flex-1 text-xs text-slate-500">
              <Typography
                variant="body2"
                className="font-semibold text-slate-800"
              >
                {money(amount, data.price?.currency)} · {t(selectedPlan.name)}
              </Typography>
              {selectedPlan.description && (
                <Typography variant="caption">
                  {selectedPlan.description}
                </Typography>
              )}
              <Typography variant="caption" component="p" className="mt-1">
                {selectedPlan.included_features
                  .map((key) => featureNames.get(key) ?? key)
                  .join(" · ")}
              </Typography>
            </Box>
          )}
        </Stack>
      ) : (
        <Typography variant="caption" className="mt-4 block text-amber-800">
          {t("Plans and pricing are not yet configured by Super Admin.")}
        </Typography>
      )}
      {!loading && data?.price?.active && !data.gateway_configured && (
        <Typography variant="caption" className="mt-3 block text-amber-800">
          {t(
            "Checkout is unavailable because payment gateway credentials are not configured.",
          )}
        </Typography>
      )}
      {data && (
        <section aria-label={`${label} billing payments`} className="mt-5">
          <Typography variant="subtitle2" className="font-semibold">
            {t("Payment history")} · {label}
          </Typography>
          <StandalonePaymentHistory
            payments={data.payments ?? []}
            label={label}
          />
        </section>
      )}
    </MainCard>
  );
}
