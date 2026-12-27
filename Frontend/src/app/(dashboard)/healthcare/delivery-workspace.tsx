"use client";

import Link from "next/link";
import { useContext, useState, type FormEvent } from "react";
import { UiAlert, UiButton, UiInput, UiSelect } from "@/components/product-ui";
import { WorkspaceAccessContext } from "@/components/workspace-access-context";
import { canOpenWorkspacePage } from "@/lib/navigation-access";
import { activeBranchId } from "@/lib/api";
import { Field, Load, Pagination, Table, healthcare, useData } from "./workspace";
import { WorkspacePanel, WorkspacePanelBody } from "./workspace-panel";

type Row = Record<string, unknown> & { id: string; version?: number; actions?: string[]; status?: string };
type Page = { results: Row[]; count: number; next: string | null; previous: string | null };
type Input = { name: string; label?: string; type?: string; required?: boolean; choices?: { id: string; label: string }[] };
type Schema = { fields: Input[]; can_create: boolean; actions: Record<string, string[]> };
type Mode = "advanced" | "integrations" | "administration" | "intelligence" | "readiness";
const names = { advanced: "Advanced operations", integrations: "Healthcare Integration Hub", administration: "Healthcare administration",
  intelligence: "Operational intelligence", readiness: "Healthcare readiness and module settings" };
const clinical = ["patients", "consents", "practitioners", "availability", "appointments", "beds", "encounters", "lab-tests", "lab-orders", "prescriptions", "duties", "grants"];
const nice = (value: string) => value.replaceAll("_", " ").replaceAll("-", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
const field = (name: string, type = "text", required = true): Input => ({ name, type, required });
const configurations: Record<string, { path: string; fields: Input[] }> = {
  "asset-activity": { path: "assets/activity", fields: [field("asset"), { name: "kind", type: "select", choices: [{ id: "DOWNTIME", label: "Downtime" }, { id: "UTILIZATION", label: "Utilization" }] }, field("started_at", "datetime-local"), field("ended_at", "datetime-local", false), field("reference")] },
  "spare-parts": { path: "assets/parts", fields: [field("work_order"), field("stock_movement")] },
  "budgets": { path: "budgets", fields: [field("department"), field("starts_on", "date"), field("ends_on", "date"), field("amount", "number"), field("reference")] },
  "payables": { path: "payables", fields: [] },
  "telemetry": { path: "telemetry", fields: [field("asset"), field("source_reference"), field("measured_at", "datetime-local"), { name: "metric", type: "select", choices: ["running_hours", "cycle_count", "ambient_temperature", "power_kwh"].map((id) => ({ id, label: nice(id) })) }, field("value", "number"), field("unit")] },
  "grants": { path: "administration/grants", fields: [field("membership"), field("department"), { name: "role", type: "select", choices: ["ADMINISTRATOR", "PRACTITIONER", "NURSE", "RECEPTION", "LAB", "PHARMACY", "COMPLIANCE"].map((id) => ({ id, label: nice(id) })) }] },
  "connections": { path: "integrations", fields: [field("name"), field("department"), { name: "adapter", type: "select", choices: ["REST", "FHIR", "WEBHOOK", "CSV", "XLSX", "HL7", "DICOMWEB", "SFTP"].map((id) => ({ id, label: id })) }, field("endpoint", "url", false), field("interval_minutes", "number"), field("bearer_token", "password", false)] },
  "jobs": { path: "integrations/jobs", fields: [] },
};
const importFields = ["source_id", "service_date", "kind", "invoice_reference", "expected", "billed", "collected", "discount", "discount_authorized"];

function Fields({ fields }: { fields: Input[] }) {
  return <>{fields.map((entry) => <Field key={entry.name} label={entry.label || nice(entry.name)}>
    {entry.type === "select" ? <UiSelect name={entry.name} required={entry.required !== false}>
      <option value="">Choose {entry.label || nice(entry.name)}</option>
      {entry.choices?.map((choice) => <option key={choice.id} value={choice.id}>{choice.label}</option>)}
    </UiSelect> : entry.type === "textarea" ? <textarea name={entry.name} required={entry.required !== false} rows={5} className="w-full rounded-lg border p-2" /> :
      <UiInput name={entry.name} type={entry.type || "text"} required={entry.required !== false} step={entry.type === "number" ? "0.001" : undefined} />}
  </Field>)}</>;
}

function values(form: HTMLFormElement, fields: Input[]) {
  const data: Record<string, unknown> = {};
  const input = new FormData(form);
  for (const field of fields) {
    const value = String(input.get(field.name) ?? "");
    if (!value && field.required === false) {
      if (field.type === "date" || field.type === "datetime-local") data[field.name] = null;
      continue;
    }
    data[field.name] = field.type === "datetime-local" && value ? new Date(value).toISOString() : value;
  }
  return data;
}

function Details({ row }: { row: Row }) {
  return <dl className="grid gap-3 sm:grid-cols-2">{Object.entries(row).filter(([key]) => key !== "actions" && key !== "instructions").map(([key, value]) =>
    <div key={key} className="min-w-0"><dt className="text-sm text-slate-500">{nice(key)}</dt><dd className="break-words">{
      value === null ? "—" : typeof value === "object" ? <dl>{Object.entries(value as Record<string, unknown>).map(([label, text]) =>
        <div key={label}>{nice(label)}: {String(text)}</div>)}</dl> : String(value)}</dd></div>)}</dl>;
}

export function HealthcareDeliveryWorkspace({ mode }: { mode: Mode }) {
  const access = useContext(WorkspaceAccessContext);
  const allowed = canOpenWorkspacePage(`/healthcare/${mode}`, access);
  const writable = allowed && access?.workspace_writable !== false && access?.role !== "AUDITOR";
  const [branch, setBranch] = useState(activeBranchId);
  const [resource, setResource] = useState(mode === "administration" ? "patients" : mode === "integrations" ? "connections" : "asset-activity");
  const [revision, refresh] = useState(0);
  const [number, choosePage] = useState(1);
  const [selected, select] = useState<Row | null>(null);
  const [search, setSearch] = useState("");
  const [busy, working] = useState(false);
  const [notice, notify] = useState("");
  const [error, fail] = useState("");
  const query = new URLSearchParams({ branch: branch || "all", page: String(number), search });
  const options = useData<{ branches: { id: string; name: string }[] }>(allowed ? "options?branch=all" : null, 0);
  const modules = useData<{ modules: { key: string; name: string; enabled: boolean; acceptance: string }[]; can_configure: boolean }>(allowed ? "modules" : null, revision);
  const moduleKey = mode === "administration" ? "operations" : mode;
  const enabled = mode === "readiness" || modules.data?.modules.some((row) => row.key === moduleKey && row.enabled);
  const config = configurations[resource];
  const endpoint = mode === "administration" && resource !== "grants" ? `administration/${resource}` : config?.path;
  const schema = useData<Schema>(allowed && enabled && mode === "administration" && resource !== "grants" ? `${endpoint}?${query}&schema=1` : null, revision);
  const rows = useData<Page>(allowed && enabled && endpoint && mode !== "readiness" && mode !== "intelligence" ? `${endpoint}?${query}` : null, revision);
  const intelligence = useData<Record<string, unknown>>(allowed && enabled && mode === "intelligence" ? `intelligence?${query}` : null, revision);
  const readiness = useData<{ production_ready: boolean; checks: { area: string; configured: boolean; detail: string }[]; validation_order: string[] }>(allowed && mode === "readiness" ? "readiness" : null, revision);
  const formFields = schema.data?.fields ?? config?.fields ?? [];
  async function change(path: string, data: object | FormData, method = "POST") {
    working(true); fail(""); notify("");
    try {
      await healthcare(`${path}?${query}`, { method, body: data instanceof FormData ? data : JSON.stringify(data) });
      refresh((value) => value + 1); select(null); notify("Saved. Consolidated acceptance testing is pending.");
    } catch (failure) { fail(failure instanceof Error ? failure.message : "Could not save the change."); }
    finally { working(false); }
  }
  async function download(path: string, filename: string) {
    fail("");
    try {
      const result = await healthcare(`${path}?${query}`);
      const url = URL.createObjectURL(await result.blob());
      const link = document.createElement("a"); link.href = url; link.download = filename; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { fail(failure instanceof Error ? failure.message : "Download failed."); }
  }
  if (!access) return <p>Loading workspace…</p>;
  if (!allowed) return <UiAlert role="alert">This Healthcare workspace is unavailable for your role.</UiAlert>;
  return <main className="mx-auto max-w-screen-2xl space-y-5 px-4 py-5 sm:px-6">
    <header><p className="text-sm text-slate-500">KriyoHealth</p><h1 className="text-2xl font-semibold">{names[mode]}</h1>
      <p>Implementation preview. Consolidated validation and production approval are pending.</p></header>
    <Load state={options}>{(data) => <Field label="Branch"><UiSelect value={branch} onChange={(event) => {
      setBranch(event.target.value); choosePage(1); select(null);
    }}><option value="">All accessible branches</option>{data.branches.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</UiSelect></Field>}</Load>
    <div className="flex flex-wrap gap-4">{(["advanced", "integrations", "administration", "intelligence", "readiness"] as Mode[])
      .filter((key) => canOpenWorkspacePage(`/healthcare/${key}`, access)).map((key) => <Link className="underline" href={`/healthcare/${key}`} key={key}>{names[key]}</Link>)}</div>
    {error && <UiAlert role="alert">{error}</UiAlert>}{notice && <UiAlert role="status">{notice}</UiAlert>}
    {mode !== "readiness" && !enabled && <UiAlert role="status">This optional module is disabled. An organization-wide owner can enable it in Healthcare readiness settings. Clinical role grants remain separate.</UiAlert>}
    {mode === "readiness" && <>
      <WorkspacePanel><WorkspacePanelBody><h2>Module controls</h2><Load state={modules}>{(data) => <Table headings={["Module", "Enabled", "Acceptance", "Action"]} rows={data.modules.map((row) =>
        [row.name, row.enabled ? "Yes" : "No", nice(row.acceptance), data.can_configure && writable ? <UiButton key={row.key} disabled={busy} onClick={() =>
          void change("modules", { module: row.key, enabled: !row.enabled }, "PATCH")}>{row.enabled ? "Disable" : "Enable"} {row.name}</UiButton> : "Owner configuration required"])} />}</Load></WorkspacePanelBody></WorkspacePanel>
      <WorkspacePanel><WorkspacePanelBody><h2>Readiness evidence</h2><Load state={readiness}>{(data) => <>
        <p>Production ready: {data.production_ready ? "Yes" : "No"}. A configured service still needs deployment validation.</p>
        <Table headings={["Area", "Configured", "Remaining evidence"]} rows={data.checks.map((row) => [row.area, row.configured ? "Yes" : "No", row.detail])} />
        <ol className="list-decimal space-y-2 pl-5">{data.validation_order.map((item) => <li key={item}>{item}</li>)}</ol>
      </>}</Load></WorkspacePanelBody></WorkspacePanel>
    </>}
    {enabled && mode === "intelligence" && <Load state={intelligence}>{(data) => <>
      <p>{String(data.limitations)}</p>{["demand", "invoice_anomalies", "rejected_claims", "maintenance"].map((key) =>
        <WorkspacePanel key={key}><WorkspacePanelBody><h2>{nice(key)}</h2>
          {(data[key] as Row[])?.length ? <Table headings={Object.keys((data[key] as Row[])[0])} rows={(data[key] as Row[]).map((row) => Object.values(row).map(String))} /> : <p>No qualifying observations.</p>}
        </WorkspacePanelBody></WorkspacePanel>)}
    </>}</Load>}
    {enabled && !["readiness", "intelligence"].includes(mode) && <>
      <nav aria-label="Workflow sections" className="flex flex-wrap gap-2">{(mode === "administration" ? clinical : mode === "integrations" ? ["connections", "jobs"] : ["asset-activity", "spare-parts", "budgets", "payables", "telemetry"])
        .map((key) => <UiButton key={key} aria-pressed={resource === key} onClick={() => { setResource(key); choosePage(1); select(null); }}>{nice(key)}</UiButton>)}</nav>
      <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>{nice(resource)}</h2>
        {mode === "administration" && <Field label="Search administrative reference"><UiInput value={search} onChange={(event) => { setSearch(event.target.value); choosePage(1); }} /></Field>}
        <Load state={rows}>{(data) => <><Table headings={["Record", "Department", "State", "Action"]} rows={data.results.map((row) =>
          [String(row.reference ?? row.name ?? row.invoice ?? row.code ?? row.id), String(row.department ?? "—"), String(row.status ?? row.kind ?? (row.approved ? "Approved" : "—")),
            <UiButton key={row.id} disabled={busy} onClick={() => select(row)}>Open {String(row.reference ?? row.name ?? row.code ?? row.id)}</UiButton>])} />
          <Pagination data={data} number={number} update={choosePage} /></>}</Load>
        {selected && <section className="space-y-4"><h3>Record details</h3><Details row={selected} />
          {resource === "lab-orders" && <div className="flex gap-2"><UiButton onClick={() => void download(`administration/lab-orders/${selected.id}/report`, "sample-label.pdf")}>Download verified laboratory report</UiButton>
            <UiButton onClick={() => void download(`administration/lab-orders/${selected.id}/report?label=1&`, "sample-label.pdf")}>Download sample label</UiButton></div>}
          {writable && (selected.actions ?? []).map((action) => {
            const names = schema.data?.actions[action] ?? [];
            const fields = names.map((name) => field(name, name === "result" ? "textarea" : name.endsWith("_at") ? "datetime-local" : "text"));
            return <form key={action} className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
              event.preventDefault(); void change(`${endpoint}/${selected.id}`, { ...values(event.currentTarget, fields), action, version: selected.version }, "PATCH");
            }}><Fields fields={fields} /><UiButton disabled={busy} type="submit">{nice(action)}</UiButton></form>;
          })}
          {writable && resource === "budgets" && !selected.approved && <UiButton disabled={busy} onClick={() => void change(`budgets/${selected.id}`, { version: selected.version }, "PATCH")}>Approve budget as another finance user</UiButton>}
          {writable && resource === "asset-activity" && !selected.ended_at && <form className="flex flex-wrap gap-3" onSubmit={(event) => {
            event.preventDefault(); void change(`assets/activity/${selected.id}`, { ...values(event.currentTarget, [field("ended_at", "datetime-local")]), version: selected.version }, "PATCH");
          }}><Fields fields={[field("ended_at", "datetime-local")]} /><UiButton disabled={busy}>Close activity</UiButton></form>}
          {writable && resource === "payables" && <>
            <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); void change(`payables/${selected.id}`, {
              ...values(event.currentTarget, [field("amount", "number")]), invoice_id: selected.id, idempotency_key: crypto.randomUUID(),
            }); }}><Fields fields={[field("amount", "number")]} /><UiButton disabled={busy}>Prepare ERP payout instruction</UiButton></form>
            <p>Payout instructions use existing ERP maker/checker controls. This workspace does not execute bank transfers.</p>
            {(selected.instructions as Row[] ?? []).map((instruction) => <section key={instruction.id}><Details row={instruction} />
              {instruction.status === "AWAITING_APPROVAL" && <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
                event.preventDefault(); void change(`payables/instructions/${instruction.id}`, values(event.currentTarget, [field("decision"), field("note")]), "POST");
              }}><Fields fields={[{ name: "decision", type: "select", choices: ["APPROVE", "REJECT"].map((id) => ({ id, label: nice(id) })) }, field("note")]} /><UiButton disabled={busy}>Record independent payout review</UiButton></form>}
            </section>)}
          </>}
          {writable && resource === "connections" && <>
            <p>REST/FHIR pulls are read-only and use the ERP&apos;s approved-origin transport. HL7, DICOMweb, SFTP and source-specific connectors require approved source exports and interface validation.</p>
            {["ENABLE", "DISABLE", "PULL"].filter((action) => action === "DISABLE" ? selected.enabled : action === "ENABLE" ? !selected.enabled && selected.remote_pull_available : selected.remote_pull_available).map((action) =>
              <UiButton key={action} disabled={busy} onClick={() => void change(`integrations/${selected.id}`, { action, version: selected.version, idempotency_key: crypto.randomUUID() })}>{nice(action)}</UiButton>)}
            <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); const data = new FormData(event.currentTarget);
              data.set("action", "STAGE"); data.set("idempotency_key", crypto.randomUUID()); void change(`integrations/${selected.id}`, data);
            }}><Field label="Stage source financial export"><UiInput name="file" type="file" accept=".csv,.xlsx" required /></Field><UiButton disabled={busy}>Stage financial export</UiButton></form>
          </>}
          {writable && resource === "jobs" && ["STAGED", "RETRY"].includes(selected.status ?? "") && <UiButton disabled={busy} onClick={() => void change(`integrations/jobs/${selected.id}`, {})}>Apply staged financial records</UiButton>}
          {writable && resource === "grants" && <UiButton disabled={busy} onClick={() => void change(`administration/grants/${selected.id}`, {}, "DELETE")}>Revoke clinical access</UiButton>}
        </section>}
      </WorkspacePanelBody></WorkspacePanel>
      {writable && branch && formFields.length > 0 && (mode !== "administration" || resource === "grants" || schema.data?.can_create) &&
        <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2>Add {nice(resource)}</h2>
          <p>Times use your browser&apos;s local timezone. References link existing ERP or authorized administrative records.</p>
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault(); const data = values(event.currentTarget, formFields);
            if (mode === "administration" && resource !== "grants") data.department = new FormData(event.currentTarget).get("department");
            if (resource === "connections") {
              data.credentials = data.bearer_token ? { bearer_token: data.bearer_token } : {}; delete data.bearer_token;
              const form = new FormData(event.currentTarget); data.mappings = Object.fromEntries(importFields.map((key) => [key, String(form.get(`mapping_${key}`) || key)]));
            }
            void change(endpoint!, data);
          }}>
            {mode === "administration" && resource !== "grants" && <Fields fields={[field("department")]} />}
            <Fields fields={formFields} />
            {resource === "connections" && <fieldset className="col-span-full grid gap-3 sm:grid-cols-2"><legend>Financial field mapping</legend>
              {importFields.map((key) => <Field key={key} label={`${nice(key)} source path`}><UiInput name={`mapping_${key}`} defaultValue={key} required /></Field>)}
            </fieldset>}
            <UiButton type="submit" disabled={busy}>Save {nice(resource)}</UiButton>
          </form>
        </WorkspacePanelBody></WorkspacePanel>}
    </>}
  </main>;
}
