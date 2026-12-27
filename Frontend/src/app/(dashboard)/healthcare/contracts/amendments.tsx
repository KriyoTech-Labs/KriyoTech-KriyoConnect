"use client";

import { useState } from "react";
import { UiAlert, UiButton, UiInput } from "@/components/product-ui";
import { Field, Load, Table, healthcare, useData } from "../workspace";

type Rate = { item_code: string; uom: string; unit_rate: string };
type Amendment = { id: number; status: string; version: number; effective_date: string; expiry_date: string;
  reason: string; evidence_reference: string; rates: Rate[] };
type Detail = { version: number; amendments: Amendment[];
  current_terms: { effective_date: string; expiry_date: string; rates: Rate[] } };

export function Amendments({ id, query, writable, updated }: {
  id: string; query: string; writable: boolean; updated: () => void;
}) {
  const [revision, refresh] = useState(0);
  const [busy, working] = useState(false);
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const [rates, setRates] = useState<Rate[] | null>(null);
  const detail = useData<Detail>(`contracts/${id}?${query}`, revision);
  async function save(path: string, body: object) {
    working(true); fail(""); notify("");
    try {
      await healthcare(`contracts/${id}/amendments${path}?${query}`, { method: "POST", body: JSON.stringify(body) });
      refresh((value) => value + 1); updated(); setRates(null); notify("Amendment saved.");
    } catch (failure) { fail(failure instanceof Error ? failure.message : "Could not save amendment."); }
    finally { working(false); }
  }
  return <section className="space-y-4" aria-label="Contract amendments">
    <h3>Amendments and current terms</h3>
    {error && <UiAlert role="alert">{error}</UiAlert>}
    {notice && <UiAlert role="status">{notice}</UiAlert>}
    <Load state={detail}>{(data) => <>
      <p>Current coverage: {data.current_terms.effective_date} to {data.current_terms.expiry_date}</p>
      <Table headings={["Item", "Unit", "Current rate"]} rows={data.current_terms.rates.map((rate) => [rate.item_code, rate.uom, rate.unit_rate])} />
      {data.amendments.map((row) => <section key={row.id} className="space-y-2 rounded-lg border p-3" aria-label={`Amendment ${row.id}`}>
        <h4>Amendment {row.id} · {row.status}</h4>
        <p>{row.effective_date} to {row.expiry_date} · {row.reason}</p>
        <p>Evidence: {row.evidence_reference}</p>
        <Table headings={["Item", "Unit", "Proposed rate"]} rows={row.rates.map((rate) => [rate.item_code, rate.uom, rate.unit_rate])} />
        {writable && ["DRAFT", "APPROVAL_PENDING"].includes(row.status) && <UiButton disabled={busy}
          onClick={() => void save(`/${row.id}`, { version: row.version, action: row.status === "DRAFT" ? "SUBMIT" : "APPROVE" })}>
          {row.status === "DRAFT" ? "Submit amendment" : "Approve amendment"} {row.id}
        </UiButton>}
      </section>)}
      {writable && <details className="space-y-3"><summary>Prepare amendment</summary>
        <p>Approved amendments replace the complete rate schedule from their effective date. Earlier invoice dates retain earlier terms.</p>
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
          event.preventDefault();
          void save("", { ...Object.fromEntries(new FormData(event.currentTarget)), base_version: data.version,
            rates: rates ?? data.current_terms.rates });
        }}>
          <Field label="Amendment effective date"><UiInput name="effective_date" type="date" required /></Field>
          <Field label="Amendment expiry date"><UiInput name="expiry_date" type="date" required /></Field>
          <Field label="Amendment reason"><UiInput name="reason" maxLength={500} required /></Field>
          <Field label="Amendment evidence reference"><UiInput name="evidence_reference" maxLength={100} required /></Field>
          <fieldset className="col-span-full space-y-3"><legend>Replacement rate schedule</legend>
            {(rates ?? data.current_terms.rates).map((rate, index) => <div key={index} className="grid gap-2 sm:grid-cols-3">
              {(["item_code", "uom", "unit_rate"] as const).map((key) => <Field key={key}
                label={`Amendment rate ${index + 1} ${{ item_code: "item code", uom: "unit", unit_rate: "amount" }[key]}`}>
                <UiInput value={rate[key]} required type={key === "unit_rate" ? "number" : "text"} min="0" step="0.000001"
                  onChange={(event) => setRates((rates ?? data.current_terms.rates).map((item, position) =>
                    position === index ? { ...item, [key]: event.target.value } : item))} />
              </Field>)}
              {(rates ?? data.current_terms.rates).length > 1 && <UiButton type="button" onClick={() =>
                setRates((rates ?? data.current_terms.rates).filter((_, position) => position !== index))}>Remove rate {index + 1}</UiButton>}
            </div>)}
            <UiButton type="button" disabled={(rates ?? data.current_terms.rates).length >= 100} onClick={() =>
              setRates([...(rates ?? data.current_terms.rates), { item_code: "", uom: "", unit_rate: "" }])}>Add amendment rate</UiButton>
          </fieldset>
          <UiButton type="submit" disabled={busy}>Create amendment draft</UiButton>
        </form>
      </details>}
    </>}</Load>
  </section>;
}
