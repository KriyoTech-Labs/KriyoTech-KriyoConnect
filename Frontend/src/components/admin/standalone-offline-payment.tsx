"use client";

import { useId, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { useLanguage } from "@/components/language-provider";

export type OfflineAssignment = {
  id: string;
  amount_paise: number;
  recorded_paise: number;
  remaining_paise: number;
  currency: string;
  today: string;
};

export function StandaloneOfflinePayment({
  product,
  label,
  subscriptionId,
  assignment,
  onRecorded,
}: {
  product: "healthcare" | "kriyocrm";
  label: string;
  subscriptionId: string;
  assignment: OfflineAssignment;
  onRecorded: () => Promise<void>;
}) {
  const { t } = useLanguage();
  const fileId = useId();
  const [amount, setAmount] = useState(
    (assignment.remaining_paise / 100).toFixed(2),
  );
  const [paidOn, setPaidOn] = useState(assignment.today);
  const [reference, setReference] = useState("");
  const [method, setMethod] = useState("BANK_TRANSFER");
  const [reason, setReason] = useState("");
  const [receipt, setReceipt] = useState<File | null>(null);
  const [requestKey] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function record(event: FormEvent) {
    event.preventDefault();
    if (busy || !receipt) return;
    setBusy(true);
    setError("");
    try {
      const form = new FormData();
      form.set("assignment_id", assignment.id);
      form.set("request_key", requestKey);
      form.set("amount_paise", String(Math.round(Number(amount) * 100)));
      form.set("payment_date", paidOn);
      form.set("reference", reference.trim());
      form.set("payment_method", method);
      form.set("reason", reason.trim());
      form.set("receipt", receipt);
      const response = await apiFetch(
        `/admin/products/${product}/subscriptions/${subscriptionId}/offline-payments`,
        { method: "POST", body: form },
      );
      const body = await response.json();
      if (!response.ok)
        throw new Error(body.error || body.detail || JSON.stringify(body));
      await onRecorded();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not record offline payment.",
      );
    } finally {
      setBusy(false);
    }
  }
  const inputClass =
    "mt-1 min-h-10 w-full rounded-lg border border-line bg-white px-3 text-sm";
  return (
    <section
      aria-label={`${label} offline payment`}
      className="mt-4 rounded-xl border border-line bg-slate-50 p-4"
    >
      <h3 className="font-semibold">
        {t("Record offline payment")} · {label}
      </h3>
      <p className="mt-1 text-xs text-slate-600">
        {t("Unpaid assignment balance")}:{" "}
        {new Intl.NumberFormat("en-IN", {
          style: "currency",
          currency: assignment.currency,
        }).format(assignment.remaining_paise / 100)}
        .{" "}
        {t(
          "Recording money received does not change the assigned access period.",
        )}
      </p>
      {assignment.remaining_paise <= 0 ? (
        <p role="status" className="mt-2 text-sm text-forest">
          {t("This assignment is fully paid.")}
        </p>
      ) : (
        <form
          onSubmit={record}
          className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3"
        >
          <label className="text-xs font-semibold">
            {t("Payment amount")} · {assignment.currency}
            <input
              aria-label={t("Payment amount")}
              required
              disabled={busy}
              type="number"
              min="0.01"
              max={assignment.remaining_paise / 100}
              step="0.01"
              value={amount}
              onChange={(event) => setAmount(event.target.value)}
              className={inputClass}
            />
          </label>
          <label className="text-xs font-semibold">
            {t("Payment date")}
            <input
              aria-label={t("Payment date")}
              required
              disabled={busy}
              type="date"
              max={assignment.today}
              value={paidOn}
              onChange={(event) => setPaidOn(event.target.value)}
              className={inputClass}
            />
          </label>
          <label className="text-xs font-semibold">
            {t("Payment reference")}
            <input
              aria-label={t("Payment reference")}
              required
              maxLength={120}
              disabled={busy}
              value={reference}
              onChange={(event) => setReference(event.target.value)}
              className={inputClass}
            />
          </label>
          <label className="text-xs font-semibold">
            {t("Payment method")}
            <select
              aria-label={t("Payment method")}
              disabled={busy}
              value={method}
              onChange={(event) => setMethod(event.target.value)}
              className={inputClass}
            >
              {[
                "BANK_TRANSFER",
                "NEFT",
                "RTGS",
                "IMPS",
                "CHEQUE",
                "UPI_OFFLINE",
                "CASH",
              ].map((value) => (
                <option key={value} value={value}>
                  {t(value.replaceAll("_", " "))}
                </option>
              ))}
            </select>
          </label>
          <label htmlFor={fileId} className="text-xs font-semibold">
            {t("Payment receipt")}
            <input
              id={fileId}
              aria-label={t("Payment receipt")}
              required
              disabled={busy}
              type="file"
              accept="application/pdf,image/png,image/jpeg"
              onChange={(event) => setReceipt(event.target.files?.[0] ?? null)}
              className="mt-1 block w-full text-sm"
            />
            <span className="mt-1 block font-normal text-slate-500">
              {t(
                "PDF, PNG or JPEG, up to 10 MB. Receipt uploads are malware scanned.",
              )}
            </span>
          </label>
          <label className="text-xs font-semibold">
            {t("Payment recording reason")}
            <input
              aria-label={t("Payment recording reason")}
              required
              minLength={8}
              maxLength={500}
              disabled={busy}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              className={inputClass}
            />
          </label>
          {error && (
            <p
              role="alert"
              className="text-sm text-red-700 sm:col-span-2 xl:col-span-3"
            >
              {error}
            </p>
          )}
          <button
            disabled={busy || !receipt}
            className="rounded-lg bg-forest px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 sm:col-span-2 xl:col-span-3"
          >
            {busy ? t("Recording…") : t("Record offline payment")}
          </button>
        </form>
      )}
    </section>
  );
}
