"use client";

import { useState } from "react";
import { UiAlert, UiButton, UiInput } from "@/components/product-ui";
import { Field, Load, Table, healthcare, useData } from "../workspace";

type Detail = { version: number; status: string; tariff_mappings: {
  id: number; service_code: string; service_unit: string; item_code: string; uom: string }[] };

export function TariffMappings({ id, query, writable, updated }: {
  id: string; query: string; writable: boolean; updated: () => Promise<void>;
}) {
  const [revision, refresh] = useState(0);
  const [busy, working] = useState(false);
  const [error, fail] = useState("");
  const detail = useData<Detail>(`contracts/${id}?${query}`, revision);
  return <section className="space-y-3" aria-label="Insurer tariff mappings">
    <h3>Insurer service mappings</h3>
    <p>Map service codes to the contract rate schedule before submission. Approval activates mappings for claims in this branch and department.</p>
    {error && <UiAlert role="alert">{error}</UiAlert>}
    <Load state={detail}>{(data) => <>
      <Table headings={["Service code", "Service unit", "Contract item", "Rate unit"]} rows={data.tariff_mappings.map((row) =>
        [row.service_code, row.service_unit, row.item_code, row.uom])} />
      {writable && data.status === "DRAFT" && <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (event) => {
        event.preventDefault();
        const values = Object.fromEntries(new FormData(event.currentTarget));
        working(true); fail("");
        try {
          await healthcare(`contracts/${id}/tariff-mappings?${query}`, { method: "POST", body: JSON.stringify({ ...values, version: data.version }) });
          await updated(); refresh((value) => value + 1);
        } catch (failure) { fail(failure instanceof Error ? failure.message : "Could not add tariff mapping."); }
        finally { working(false); }
      }}>
        {([["service_code", "Mapped service code"], ["service_unit", "Mapped service unit"],
          ["item_code", "Mapped contract item"], ["uom", "Mapped rate unit"]] as const).map(([name, label]) =>
          <Field key={name} label={label}><UiInput name={name} required /></Field>)}
        <UiButton type="submit" disabled={busy}>Add insurer service mapping</UiButton>
      </form>}
    </>}</Load>
  </section>;
}
