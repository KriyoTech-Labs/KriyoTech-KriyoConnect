"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Image from "next/image";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useLanguage } from "@/components/language-provider";
import {
  UiAlert,
  UiButton,
  UiInput,
  UiLabel,
  UiSection,
  UiText,
} from "@/components/admin/admin-ui";

type Product = "healthcare" | "kriyocrm";
type PriceField =
  "monthly_price" | "quarterly_price" | "semi_annual_price" | "annual_price";
type Feature = { key: string; name: string; description: string };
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
type PlanDraft = Omit<Plan, PriceField> & Record<PriceField, string>;
type ProductPrice = {
  product: Product;
  active: boolean;
  currency: string;
  revision: number;
  plans: Plan[];
  features: Feature[];
};

const cycles: { key: PriceField; label: string }[] = [
  { key: "monthly_price", label: "Monthly" },
  { key: "quarterly_price", label: "Quarterly (3 months)" },
  { key: "semi_annual_price", label: "Semi-annual (6 months)" },
  { key: "annual_price", label: "Annual (12 months)" },
];

function toDraft(plan: Plan): PlanDraft {
  return {
    ...plan,
    included_features: plan.included_features ?? [],
    monthly_price: (plan.monthly_price / 100).toFixed(2),
    quarterly_price: (plan.quarterly_price / 100).toFixed(2),
    semi_annual_price: (plan.semi_annual_price / 100).toFixed(2),
    annual_price: (plan.annual_price / 100).toFixed(2),
  };
}

export function StandaloneProductPricing({
  product,
  label,
  onSaved,
}: {
  product: Product;
  label: string;
  onSaved?: () => void;
}) {
  const { t } = useLanguage();
  const [price, setPrice] = useState<ProductPrice | null>(null);
  const [plans, setPlans] = useState<PlanDraft[]>([]);
  const [active, setActive] = useState(false);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const response = await apiFetch(`/admin/products/${product}/pricing`);
    const body = await response.json();
    if (!response.ok)
      throw new Error(
        body.detail || body.error || `Could not load ${label} pricing.`,
      );
    const next = body as ProductPrice;
    setPrice(next);
    setActive(next.active);
    setPlans((next.plans ?? []).map(toDraft));
  }, [label, product]);

  useEffect(() => {
    void load().catch((error) =>
      setMessage(
        error instanceof Error
          ? error.message
          : `Could not load ${label} pricing.`,
      ),
    );
  }, [label, load]);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      const response = await apiFetch(`/admin/products/${product}/pricing`, {
        method: "PATCH",
        body: JSON.stringify({
          active,
          plans: plans.map((plan) => ({
            ...plan,
            ...Object.fromEntries(
              cycles.map(({ key }) => [
                key,
                Math.round(Number(plan[key]) * 100),
              ]),
            ),
          })),
          reason,
        }),
      });
      const body = await response.json();
      if (!response.ok)
        throw new Error(body.detail || body.error || JSON.stringify(body));
      setMessage(`${label} pricing and feature plans saved.`);
      setReason("");
      await load();
      onSaved?.();
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : `Could not save ${label} pricing.`,
      );
    } finally {
      setBusy(false);
    }
  }

  function updatePlan(
    index: number,
    field: keyof PlanDraft,
    value: string | boolean | string[],
  ) {
    setPlans((current) =>
      current.map((plan, row) =>
        row === index ? { ...plan, [field]: value } : plan,
      ),
    );
  }

  function addPlan() {
    const prefix = product === "healthcare" ? "health" : "crm";
    let suffix = plans.length + 1;
    while (plans.some((plan) => plan.code === `${prefix}-plan-${suffix}`))
      suffix++;
    const code = `${prefix}-plan-${suffix}`;
    setPlans((current) => [
      ...current,
      {
        code,
        name: "New plan",
        description: "",
        active: false,
        included_features: [],
        monthly_price: "0.00",
        quarterly_price: "0.00",
        semi_annual_price: "0.00",
        annual_price: "0.00",
      },
    ]);
  }

  return (
    <UiSection
      className="mt-6 border-forest/20"
      aria-label={`${label} standalone pricing`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold">
            <Image
              src={`/product-icons/${product}.svg`}
              alt=""
              width={32}
              height={32}
            />
            {label} standalone plans & pricing
          </h2>
          <Link
            href={`/admin-console/${product === "kriyocrm" ? "crm" : "healthcare"}-dashboard`}
            className="text-xs font-semibold text-forest underline"
          >
            Assign plans to clients / manage subscriptions
          </Link>
          <UiText className="mt-1 text-xs text-slate-500">
            Separate from KriyoConnect plans. Enter prices in INR rupees;
            feature access follows the purchased plan.
          </UiText>
        </div>
        <span
          className={`rounded-full px-2.5 py-1 text-[10px] font-semibold ${active ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-600"}`}
        >
          {active ? t("Checkout available") : t("Checkout inactive")}
          {price ? ` · r${price.revision}` : ""}
        </span>
      </div>
      {message && (
        <UiAlert role="status" className="mt-3 text-xs">
          {message}
        </UiAlert>
      )}
      {plans.length === 0 && (
        <p className="mt-4 rounded-lg border border-dashed border-line p-4 text-sm text-slate-600">
          Configure at least one plan and its included features before enabling
          checkout.
        </p>
      )}
      <form onSubmit={(event) => void save(event)} className="mt-4 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <h3 className="font-semibold">{t("Standalone product plans")}</h3>
          <UiButton
            type="button"
            onClick={addPlan}
            disabled={busy || !price || plans.length >= 10}
            className="rounded-lg border border-line bg-white px-3 py-2 text-xs font-semibold text-forest"
          >
            {t("Add plan")}
          </UiButton>
        </div>
        {plans.map((plan, index) => (
          <fieldset
            key={index}
            className="grid gap-3 rounded-lg border border-line p-4 sm:grid-cols-2 xl:grid-cols-4"
          >
            <legend className="px-1 text-sm font-semibold">
              {plan.name || t("Plan")}
            </legend>
            <UiLabel className="text-xs font-semibold">
              {t("Plan code")}
              <UiInput
                required
                aria-label={t("Plan code")}
                pattern="[a-z0-9-]+"
                value={plan.code}
                onChange={(event) =>
                  updatePlan(index, "code", event.target.value)
                }
                className="mt-1 block min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal"
              />
            </UiLabel>
            <UiLabel className="text-xs font-semibold">
              {t("Plan name")}
              <UiInput
                required
                aria-label={t("Plan name")}
                minLength={2}
                value={plan.name}
                onChange={(event) =>
                  updatePlan(index, "name", event.target.value)
                }
                className="mt-1 block min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal"
              />
            </UiLabel>
            <UiLabel className="text-xs font-semibold sm:col-span-2">
              {t("Description")}
              <UiInput
                aria-label={t("Description")}
                maxLength={255}
                value={plan.description}
                onChange={(event) =>
                  updatePlan(index, "description", event.target.value)
                }
                className="mt-1 block min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal"
              />
            </UiLabel>
            <label className="flex items-center gap-2 text-xs font-medium">
              <input
                type="checkbox"
                checked={plan.active}
                onChange={(event) =>
                  updatePlan(index, "active", event.target.checked)
                }
              />
              {t("Available for checkout")}
            </label>
            <div className="sm:col-span-2 xl:col-span-4">
              <p className="mb-2 text-xs font-semibold">
                {t("Included product features")}
              </p>
              {price?.features.length ? (
                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {price.features.map((feature) => (
                    <label
                      key={feature.key}
                      className="flex items-start gap-2 text-xs"
                    >
                      <input
                        type="checkbox"
                        checked={plan.included_features.includes(feature.key)}
                        onChange={(event) =>
                          updatePlan(
                            index,
                            "included_features",
                            event.target.checked
                              ? [...plan.included_features, feature.key]
                              : plan.included_features.filter(
                                  (key) => key !== feature.key,
                                ),
                          )
                        }
                      />
                      <span>{t(feature.name)}</span>
                    </label>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-amber-800">
                  No active features are registered for this product yet.
                </p>
              )}
            </div>
            {cycles.map(({ key, label: cycleLabel }) => (
              <UiLabel key={key} className="text-xs font-semibold">
                {t(cycleLabel)} · ₹
                <UiInput
                  required
                  aria-label={`${t(cycleLabel)} · ₹`}
                  type="number"
                  min="0"
                  step="0.01"
                  value={plan[key]}
                  onChange={(event) =>
                    updatePlan(index, key, event.target.value)
                  }
                  className="mt-1 block min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal"
                />
              </UiLabel>
            ))}
            <UiButton
              type="button"
              onClick={() =>
                setPlans((current) => current.filter((_, row) => row !== index))
              }
              disabled={plans.length <= 1}
              className="self-end rounded-lg border border-line px-3 py-2 text-xs"
            >
              {t("Remove plan")}
            </UiButton>
          </fieldset>
        ))}
        <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
          <UiLabel className="text-xs font-semibold text-slate-600">
            {t("Reason for price or plan change")}
            <UiInput
              required
              minLength={8}
              maxLength={500}
              aria-label={t("Reason for price or plan change")}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              className="mt-1.5 min-h-10 w-full rounded-lg border border-line px-3 text-sm font-normal"
            />
          </UiLabel>
          <label className="flex items-center gap-2 self-end pb-2 text-xs font-medium">
            <input
              type="checkbox"
              checked={active}
              onChange={(event) => setActive(event.target.checked)}
            />
            {t("Enable standalone checkout")}
          </label>
          <UiButton
            disabled={busy || !price || !plans.length}
            className="rounded-lg bg-forest px-4 py-2.5 text-sm font-semibold text-white"
          >
            {busy ? t("Saving…") : t("Save product plans")}
          </UiButton>
        </div>
      </form>
      <UiText className="mt-3 text-[10px] leading-4 text-slate-500">
        {t(
          "Plan edits are audit logged. Existing orders retain their original price and feature snapshot.",
        )}
      </UiText>
    </UiSection>
  );
}
