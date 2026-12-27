"use client";

import { useContext, useState } from "react";
import { UiAlert, UiButton, UiInput, UiSelect } from "@/components/product-ui";
import { WorkspaceAccessContext } from "@/components/workspace-access-context";
import { activeBranchId } from "@/lib/api";
import { canOpenWorkspacePage } from "@/lib/navigation-access";
import { Field, Load, Pagination, Table, healthcare, useData } from "../workspace";
import { OverviewHeader } from "../overview";
import { WorkspacePanel, WorkspacePanelBody } from "../workspace-panel";
import { Amendments } from "./amendments";
import { ContractDocuments } from "./documents";
import { TariffMappings } from "./tariffs";

type Page<T> = { count: number; results: T[]; next: string | null; previous: string | null };
type Rate = { item_code: string; uom: string; unit_rate: string };
type Contract = { id: string; contract_number: string; title: string; counterparty: string; department: string;
  effective_date: string; expiry_date: string; currency: string; status: string; version: number; rates: Rate[];
  current_terms: { expiry_date: string }; kind: "SUPPLIER" | "INSURER" };

export default function ContractsPage() {
  const access = useContext(WorkspaceAccessContext);
  const allowed = canOpenWorkspacePage("/healthcare/contracts", access);
  const writable = allowed && access?.workspace_writable !== false && ["OWNER", "FINANCE"].includes(access?.role ?? "");
  const [branch, chooseBranch] = useState(activeBranchId);
  const [revision, refresh] = useState(0);
  const [number, choosePage] = useState(1);
  const [rates, setRates] = useState<Rate[]>([{ item_code: "", uom: "", unit_rate: "" }]);
  const [kind, chooseKind] = useState("SUPPLIER");
  const [selected, select] = useState<Contract | null>(null);
  const [busy, working] = useState(false);
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const query = new URLSearchParams({ branch: branch || "all" });
  const options = useData<{ branches: { id: string; name: string }[] }>(allowed ? "options?branch=all" : null, 0);
  const contracts = useData<Page<Contract>>(allowed ? `contracts?${query}&page=${number}` : null, revision);
  async function change(endpoint: string, body: object) {
    working(true); fail(""); notify("");
    try {
      await healthcare(`${endpoint}?${query}`, { method: "POST", body: JSON.stringify(body) });
      refresh((value) => value + 1); select(null); notify("Contract saved.");
    } catch (failure) { fail(failure instanceof Error ? failure.message : "Could not save this contract."); }
    finally { working(false); }
  }
  if (!access) return <p>Loading workspace…</p>;
  if (!allowed) return <UiAlert role="alert">Healthcare contracts are unavailable for your role.</UiAlert>;
  return <main className="mx-auto max-w-screen-2xl space-y-5 px-4 py-5 sm:px-6">
    <OverviewHeader access={access} section="contracts" />
    <Load state={options}>{(data) => <Field label="Branch"><UiSelect value={branch} onChange={(event) => {
      chooseBranch(event.target.value); choosePage(1); select(null);
    }}><option value="">All accessible branches</option>{data.branches.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</UiSelect></Field>}</Load>
    {error && <UiAlert role="alert">{error}</UiAlert>}
    {notice && <UiAlert role="status">{notice}</UiAlert>}
    <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>Supplier and insurer contracts</h2>
      <Load state={contracts}>{(data) => <>
        <Table headings={["Contract", "Counterparty", "Department", "Valid through", "Status", "Action"]} rows={data.results.map((row) => [
          row.contract_number, row.counterparty, row.department, row.current_terms.expiry_date, row.status,
          <UiButton key={row.id} disabled={busy} onClick={() => select(row)}>Open {row.contract_number}</UiButton>,
        ])} /><Pagination data={data} number={number} update={choosePage} />
      </>}</Load>
      {selected && <section className="space-y-3">
        <h3>{selected.title}</h3>
        <p>{selected.id} · Base coverage: {selected.effective_date} to {selected.expiry_date} · {selected.currency}</p>
        <Table headings={["Item code", "Unit", "Base rate"]} rows={selected.rates.map((row) => [row.item_code, row.uom, row.unit_rate])} />
        {selected.kind === "INSURER" && <TariffMappings key={`tariff-${selected.id}:${query}`} id={selected.id}
          query={query.toString()} writable={writable} updated={async () => {
            const result = await healthcare(`contracts/${selected.id}?${query}`);
            select(await result.json()); refresh((value) => value + 1);
          }} />}
        {writable && ["DRAFT", "APPROVAL_PENDING"].includes(selected.status) &&
          <UiButton disabled={busy} onClick={() => void change(`contracts/${selected.id}`, {
            version: selected.version, action: selected.status === "DRAFT" ? "SUBMIT" : "APPROVE",
          })}>{selected.status === "DRAFT" ? "Submit contract for approval" : "Approve contract"}</UiButton>}
        {selected.status === "APPROVED" && <Amendments key={`${selected.id}:${query}`} id={selected.id} query={query.toString()}
          writable={writable} updated={() => refresh((value) => value + 1)} />}
        <ContractDocuments key={`documents-${selected.id}:${query}`} id={selected.id} query={query.toString()} writable={writable} />
      </section>}
    </WorkspacePanelBody></WorkspacePanel>
    {writable && branch && <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>Prepare contract</h2>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
        event.preventDefault();
        void change("contracts", { ...Object.fromEntries(new FormData(event.currentTarget)), rates });
      }}>
        {([["contract_number", "Contract number"], ["title", "Contract title"], ["department", "Department code"],
          ["effective_date", "Effective date"], ["expiry_date", "Expiry date"]] as const).map(([name, title]) =>
            <Field key={name} label={title}><UiInput name={name} type={name.endsWith("_date") ? "date" : "text"} required /></Field>)}
        <Field label="Contract type"><UiSelect value={kind} onChange={(event) => chooseKind(event.target.value)}>
          <option value="SUPPLIER">Supplier agreement</option><option value="INSURER">Insurer tariff agreement</option>
        </UiSelect></Field>
        <Field label={kind === "INSURER" ? "Insurer ID" : "ERP supplier ID"}>
          <UiInput key={kind} name={kind === "INSURER" ? "insurer" : "vendor"} required />
        </Field>
        <Field label="Currency"><UiInput name="currency" defaultValue="INR" pattern="[A-Z]{3}" required /></Field>
        <fieldset className="col-span-full space-y-3"><legend>Contracted unit rates</legend>
          {rates.map((rate, index) => <div key={index} className="grid gap-2 sm:grid-cols-3">
            {(["item_code", "uom", "unit_rate"] as const).map((key) =>
              <Field label={`Rate ${index + 1} ${{ item_code: "item code", uom: "unit", unit_rate: "amount" }[key]}`} key={key}>
                <UiInput value={rate[key]} type={key === "unit_rate" ? "number" : "text"} step="0.000001" min="0" required
                  onChange={(event) => setRates(rates.map((row, position) => position === index ? { ...row, [key]: event.target.value } : row))} />
              </Field>)}
          </div>)}
          <UiButton type="button" disabled={rates.length >= 100} onClick={() => setRates([...rates, { item_code: "", uom: "", unit_rate: "" }])}>Add contract rate</UiButton>
        </fieldset>
        <UiButton type="submit" disabled={busy}>Create contract draft</UiButton>
      </form>
    </WorkspacePanelBody></WorkspacePanel>}
  </main>;
}

