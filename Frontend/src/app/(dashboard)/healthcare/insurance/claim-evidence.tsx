"use client";
import { useState } from "react";
import { UiAlert, UiButton, UiInput, UiSelect } from "@/components/product-ui";
import { Field, Load, Pagination, Table, healthcare, useData } from "../workspace";

type Document = { id: string; filename: string; kind: string; reference: string; size_bytes: number; created_at: string };
type Page = { count: number; results: Document[]; next: string | null; previous: string | null };

export function ClaimEvidence({ claim, writable }: { claim: string; writable: boolean }) {
  const [revision, refresh] = useState(0);
  const [number, choosePage] = useState(1);
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const [busy, working] = useState(false);
  const endpoint = `insurance/claims/${claim}/documents`;
  const rows = useData<Page>(`${endpoint}?branch=all&page=${number}`, revision);
  async function download(row: Document) {
    fail("");
    try {
      const response = await healthcare(`${endpoint}/${row.id}/download?branch=all`);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a"); link.href = url; link.download = row.filename; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { fail(failure instanceof Error ? failure.message : "Could not download claim evidence."); }
  }
  return <section className="space-y-3" aria-label="Private claim evidence"><h3>Private claim evidence</h3>
    <p>Upload authorized payer evidence only. Files require malware scanning and current claim access. Submitted evidence snapshots retain uploaded document identifiers and checksums.</p>
    {error && <UiAlert role="alert">{error}</UiAlert>}{notice && <UiAlert role="status">{notice}</UiAlert>}
    <Load state={rows}>{(data) => <><Table headings={["File", "Kind", "Evidence reference", "Size", "Action"]} rows={data.results.map((row) => [
      row.filename, row.kind, row.reference, `${row.size_bytes} bytes`, <UiButton key={row.id} onClick={() => void download(row)}>Download {row.filename}</UiButton>,
    ])} /><Pagination data={data} number={number} update={choosePage} /></>}</Load>
    {writable && <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (event) => {
      event.preventDefault(); const form = event.currentTarget; const body = new FormData(form);
      working(true); fail(""); notify("");
      try {
        await healthcare(`${endpoint}?branch=all`, { method: "POST", body });
        refresh((value) => value+1); choosePage(1); form.reset(); notify("Private claim evidence uploaded.");
      } catch (failure) { fail(failure instanceof Error ? failure.message : "Could not upload evidence."); }
      finally { working(false); }
    }}>
      <Field label="Claim evidence file"><UiInput type="file" name="file" accept=".pdf,.png,.jpg,.jpeg" required /></Field>
      <Field label="Claim evidence kind"><UiSelect name="kind"><option value="INVOICE">Invoice</option><option value="SERVICE">Service evidence</option><option value="AUTHORIZATION">Authorization</option></UiSelect></Field>
      <Field label="Uploaded claim evidence reference"><UiInput name="reference" maxLength={100} required /></Field>
      <UiButton type="submit" disabled={busy}>Upload private claim evidence</UiButton>
    </form>}
  </section>;
}
