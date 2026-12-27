"use client";

import { useState } from "react";
import { UiAlert, UiButton, UiInput } from "@/components/product-ui";
import { Field, Load, Pagination, Table, healthcare, useData } from "../workspace";

type Document = { id: string; filename: string; version: number; amendment: number | null;
  size_bytes: number; evidence_reference: string; uploaded_at: string };
type Page = { count: number; results: Document[]; next: string | null; previous: string | null };

export function ContractDocuments({ id, query, writable }: { id: string; query: string; writable: boolean }) {
  const [revision, refresh] = useState(0);
  const [number, choosePage] = useState(1);
  const [busy, working] = useState(false);
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const endpoint = `contracts/${id}/documents`;
  const documents = useData<Page>(`${endpoint}?${query}&page=${number}`, revision);
  async function download(row: Document) {
    working(true); fail("");
    try {
      const response = await healthcare(`${endpoint}/${row.id}/download?${query}`);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url; link.download = row.filename; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { fail(failure instanceof Error ? failure.message : "Could not download document."); }
    finally { working(false); }
  }
  return <section className="space-y-3" aria-label="Private contract documents">
    <h3>Private documents</h3>
    <p>Documents are downloaded through your current contract access. Upload signed commercial evidence without patient records.</p>
    {error && <UiAlert role="alert">{error}</UiAlert>}
    {notice && <UiAlert role="status">{notice}</UiAlert>}
    <Load state={documents}>{(data) => <>
      <Table headings={["Document", "Upload version", "Amendment", "Evidence", "Size", "Action"]} rows={data.results.map((row) => [
        row.filename, row.version, row.amendment ?? "Base contract", row.evidence_reference, `${row.size_bytes} bytes`,
        <UiButton key={row.id} disabled={busy} onClick={() => void download(row)}>Download {row.filename}</UiButton>,
      ])} /><Pagination data={data} number={number} update={choosePage} />
    </>}</Load>
    {writable && <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = new FormData(form);
      if (!data.get("amendment")) data.delete("amendment");
      working(true); fail(""); notify("");
      try {
        const response = await healthcare(`${endpoint}?${query}`, { method: "POST", body: data });
        await response.json();
        choosePage(1); refresh((value) => value + 1); form.reset(); notify("Private document uploaded.");
      } catch (failure) { fail(failure instanceof Error ? failure.message : "Could not upload document."); }
      finally { working(false); }
    }}>
      <Field label="Private contract file"><UiInput type="file" name="file" accept=".pdf,.png,.jpg,.jpeg" required /></Field>
      <Field label="Document evidence reference"><UiInput name="evidence_reference" maxLength={100} required /></Field>
      <Field label="Document amendment ID"><UiInput type="number" min="1" name="amendment" /></Field>
      <p>PDF, PNG or JPEG, up to 10 MB. Malware scanning must be available. Uploading evidence leaves the approval workflow unchanged.</p>
      <UiButton type="submit" disabled={busy}>Upload private document</UiButton>
    </form>}
  </section>;
}
