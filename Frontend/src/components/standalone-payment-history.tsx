"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { useLanguage } from "@/components/language-provider";

export type StandalonePayment = {
  id: string;
  amount_paise: number;
  currency: string;
  status: string;
  payment_method: string;
  billing_cycle: string;
  plan_name: string;
  created_at: string;
  paid_at: string | null;
  offline_reference: string;
  razorpay_payment_id: string;
  failure_reason?: string;
  receipt?: {
    number: string;
    filename: string;
    payment_date: string;
    download_url: string;
  } | null;
};

export function StandalonePaymentHistory({
  payments,
  label,
}: {
  payments: StandalonePayment[];
  label: string;
}) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  async function download(payment: StandalonePayment) {
    if (!payment.receipt || busy) return;
    setBusy(payment.id);
    setError("");
    try {
      const response = await apiFetch(payment.receipt.download_url, {
        cache: "no-store",
      });
      if (!response.ok) throw new Error("Could not download the receipt.");
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = payment.receipt.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not download the receipt.",
      );
    } finally {
      setBusy("");
    }
  }
  return (
    <div className="mt-3" aria-label={`${label} payment history`}>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {t(error)}
        </p>
      )}
      {!payments.length ? (
        <p className="text-sm text-slate-500">{t("No payments recorded.")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[740px] text-left text-xs">
            <thead>
              <tr className="border-b border-line text-slate-500">
                {[
                  "Payment date",
                  "Plan",
                  "Cycle",
                  "Status",
                  "Amount",
                  "Method",
                  "Reference",
                  "Receipt",
                ].map((heading) => (
                  <th key={heading} className="px-2 py-2">
                    {t(heading)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {payments.map((payment) => (
                <tr
                  key={payment.id}
                  className="border-b border-line last:border-0"
                >
                  <td className="px-2 py-2">
                    {payment.receipt?.payment_date ??
                      new Date(
                        payment.paid_at ?? payment.created_at,
                      ).toLocaleDateString("en-IN")}
                  </td>
                  <td className="px-2 py-2">{payment.plan_name || "—"}</td>
                  <td className="px-2 py-2">{t(payment.billing_cycle)}</td>
                  <td className="px-2 py-2">{t(payment.status)}</td>
                  <td className="px-2 py-2">
                    {new Intl.NumberFormat("en-IN", {
                      style: "currency",
                      currency: payment.currency,
                      minimumFractionDigits: payment.amount_paise % 100 ? 2 : 0,
                      maximumFractionDigits: 2,
                    }).format(payment.amount_paise / 100)}
                  </td>
                  <td className="px-2 py-2">
                    {t(payment.payment_method.replaceAll("_", " "))}
                  </td>
                  <td className="px-2 py-2">
                    {payment.offline_reference ||
                      payment.razorpay_payment_id ||
                      "—"}
                  </td>
                  <td className="px-2 py-2">
                    {payment.receipt ? (
                      <>
                        <span className="block">{payment.receipt.number}</span>
                        <button
                          type="button"
                          disabled={Boolean(busy)}
                          aria-label={`${t("Download receipt")} ${payment.receipt.number}`}
                          onClick={() => void download(payment)}
                          className="font-semibold text-forest underline"
                        >
                          {busy === payment.id
                            ? t("Downloading…")
                            : t("Download receipt")}
                        </button>
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
