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
type Input = { name: string; label?: string; type?: string; required?: boolean; lookup?: string; choices?: { id: string; label: string }[] };
type Schema = { fields: Input[]; can_create: boolean; actions: Record<string, string[]> };
type HospitalSummary = { metrics: { resource: string; status: string; count: number }[];
  timeline: { id: string; resource: string; reference: string; status: string; recorded_at: string }[]; notice: string };
type Mode = "advanced" | "integrations" | "administration" | "hospital" | "intelligence" | "readiness";
const names = { advanced: "Advanced operations", integrations: "Healthcare Integration Hub", administration: "Healthcare administration",
  hospital: "Hospital Management System", intelligence: "Operational intelligence", readiness: "Healthcare readiness and module settings" };
const clinical = ["patients", "consents", "practitioners", "availability", "appointments", "beds", "encounters", "lab-tests", "lab-orders", "prescriptions", "duties", "billing-evidence", "privacy-requests", "grants"];
const hospital = ["chart-entries", "emergency-queue", "patient-problems", "observations", "medication-plans", "medication-administrations", "clinical-documents", "patient-identity-links", "radiology-orders", "radiology-rooms", "surgeries", "theatres", "care-tasks", "referrals", "bed-turnovers", "patient-invoices", "patient-money", "cash-shifts", "finance-profiles", "blood-donors", "blood-units", "blood-issues", "sterile-trays", "sterilization-cycles", "specialist-episodes", "ambulance-dispatches", "mortuary-cases", "diet-orders", "waste-batches", "patients", "consents", "appointments", "encounters", "beds", "lab-orders", "prescriptions", "billing-evidence"];
const nice = (value: string) => value.toLowerCase().replaceAll("_", " ").replaceAll("-", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
const field = (name: string, type = "text", required = true): Input => ({ name, type, required });
const configurations: Record<string, { path: string; fields: Input[] }> = {
  "asset-activity": { path: "assets/activity", fields: [field("asset"), { name: "kind", type: "select", choices: [{ id: "DOWNTIME", label: "Downtime" }, { id: "UTILIZATION", label: "Utilization" }] }, field("started_at", "datetime-local"), field("ended_at", "datetime-local", false), field("reference")] },
  "spare-parts": { path: "assets/parts", fields: [field("work_order"), field("stock_movement")] },
  "budgets": { path: "budgets", fields: [field("department"), field("starts_on", "date"), field("ends_on", "date"), field("amount", "number"), field("reference")] },
  "payables": { path: "payables", fields: [] },
  "maintenance-invoices": { path: "assets/work-orders", fields: [] },
  "telemetry": { path: "telemetry", fields: [field("asset"), field("source_reference"), field("measured_at", "datetime-local"), { name: "metric", type: "select", choices: ["running_hours", "cycle_count", "ambient_temperature", "power_kwh"].map((id) => ({ id, label: nice(id) })) }, field("value", "number"), field("unit")] },
  "grants": { path: "administration/grants", fields: [field("membership"), field("department"), { name: "role", type: "select", choices: ["ADMINISTRATOR", "PRACTITIONER", "NURSE", "RECEPTION", "LAB", "PHARMACY", "COMPLIANCE", "RADIOLOGY", "PATIENT_SERVICES", "BILLING", "BLOOD_BANK", "CSSD", "AMBULANCE", "MORTUARY"].map((id) => ({ id, label: nice(id) })) }] },
  "connections": { path: "integrations", fields: [field("name"), field("department"), { name: "adapter", type: "select", choices: ["REST", "FHIR", "WEBHOOK", "CSV", "XLSX", "HL7", "DICOMWEB", "SFTP"].map((id) => ({ id, label: id })) }, field("endpoint", "url", false), { name: "records_path", label: "REST records collection path (for example records, data or results)", required: false }, field("interval_minutes", "number"), field("bearer_token", "password", false), field("username", "text", false), field("password", "password", false)] },
  "jobs": { path: "integrations/jobs", fields: [] },
};
const importFields = ["source_id", "service_date", "kind", "invoice_reference", "expected", "billed", "collected", "discount", "discount_authorized"];

function ReferenceInput({ entry, id, "aria-label": label }: { entry: Input; id?: string; "aria-label"?: string }) {
  const list = `${id || entry.name}-options`;
  const [value, setValue] = useState("");
  const [search, setSearch] = useState("");
  const [lookup, setLookup] = useState<string | null>(null);
  const [number, update] = useState(1);
  const options = useData<{ results: { id: string; label: string }[]; count: number; next: string | null; previous: string | null }>(lookup ? `${lookup}&page=${number}` : null, 0);
  const choices = options.data?.results ?? entry.choices;
  return <><UiInput id={id} aria-label={label} name={entry.name} value={value} onChange={(event) => setValue(event.target.value)} list={list} required={entry.required !== false} />
    <datalist id={list}>{choices?.map((choice) => <option key={choice.id} value={choice.id}>{choice.label}</option>)}</datalist>
    {entry.lookup && <details className="mt-2 text-sm"><summary>Find more {entry.label || nice(entry.name)} records</summary>
      <div className="mt-2 flex flex-wrap gap-2"><UiInput aria-label={`Search ${entry.label || nice(entry.name)} records`} value={search} onChange={(event) => setSearch(event.target.value)} />
        <UiButton type="button" onClick={() => { setLookup(`${entry.lookup}&search=${encodeURIComponent(search)}`); update(1); }}>Search directory</UiButton></div>
      {lookup && <Load state={options}>{(data) => <><ul className="space-y-1">{data.results.map((choice) => <li key={choice.id}>
        <UiButton type="button" onClick={() => setValue(choice.id)}>{choice.label}</UiButton>
      </li>)}</ul><Pagination data={data} number={number} update={update} /></>}</Load>}
    </details>}</>;
}

function InvoiceLineFields({ name }: { name: string }) {
  const empty = (id: number) => ({ id, code: "", description: "", quantity: "1.000", unit_price: "0.00", discount: "0.00", tax_amount: "0.00", kind: "SERVICE" });
  const [lines, setLines] = useState([empty(0)]);
  const update = (id: number, field: string, value: string) => setLines((rows) => rows.map((row) => row.id === id ? { ...row, [field]: value } : row));
  return <fieldset className="col-span-full min-w-0 space-y-4 rounded-lg border p-3"><legend className="px-1 font-medium">Invoice lines</legend>
    <input type="hidden" name={name} value={JSON.stringify(lines.map(({ id: _id, ...line }) => line))} />
    {lines.map((line, index) => <fieldset key={line.id} className="grid min-w-0 gap-3 rounded-lg border p-3 sm:grid-cols-2 lg:grid-cols-3"><legend>Line {index + 1}</legend>
      <Field label={`Service code ${index + 1}`}><UiInput value={line.code} maxLength={64} required onChange={(event) => update(line.id, "code", event.target.value)} /></Field>
      <Field label={`Service description ${index + 1}`}><UiInput value={line.description} maxLength={160} required onChange={(event) => update(line.id, "description", event.target.value)} /></Field>
      <Field label={`Line type ${index + 1}`}><UiSelect value={line.kind} onChange={(event) => update(line.id, "kind", event.target.value)}><option value="SERVICE">Service</option><option value="PACKAGE">Package</option></UiSelect></Field>
      {([['quantity', 'Quantity', '0.001', '0.001'], ['unit_price', 'Unit price', '0', '0.01'], ['discount', 'Discount', '0', '0.01'], ['tax_amount', 'Tax amount', '0', '0.01']] as const).map(([key, title, min, step]) =>
        <Field key={key} label={`${title} ${index + 1}`}><UiInput type="number" value={line[key]} required min={min} step={step} onChange={(event) => update(line.id, key, event.target.value)} /></Field>)}
      <UiButton type="button" disabled={lines.length === 1} onClick={() => setLines((rows) => rows.filter((row) => row.id !== line.id))}>Remove line {index + 1}</UiButton>
    </fieldset>)}
    <UiButton type="button" disabled={lines.length >= 100} onClick={() => setLines((rows) => [...rows, empty(Math.max(...rows.map((row) => row.id)) + 1)])}>Add invoice line</UiButton>
    <p className="text-sm text-slate-500">Use the authorized service or package price, discount and tax amount. Totals are confirmed when the invoice is saved.</p>
  </fieldset>;
}

function ObservationFields({ name }: { name: string }) {
  const [entries, setEntries] = useState<Record<string, string>>({ source_reference: "" });
  const fields = [["temperature_c", "Temperature (°C)"], ["pulse_per_min", "Pulse (per minute)"], ["respirations_per_min", "Respirations (per minute)"],
    ["oxygen_percent", "Oxygen saturation (%)"], ["systolic_mmhg", "Systolic pressure (mmHg)"], ["diastolic_mmhg", "Diastolic pressure (mmHg)"], ["weight_kg", "Weight (kg)"]];
  return <fieldset className="col-span-full min-w-0 space-y-3 rounded-lg border p-3"><legend className="px-1 font-medium">Observed vital signs</legend>
    <input type="hidden" name={name} value={JSON.stringify(Object.fromEntries(Object.entries(entries).filter(([, value]) => value !== "")))} />
    <Field label="Observation source reference"><UiInput value={entries.source_reference} maxLength={100} required onChange={(event) => setEntries((values) => ({ ...values, source_reference: event.target.value }))} /></Field>
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{fields.map(([key, title]) => <Field key={key} label={title}>
      <UiInput type="number" step="0.01" min={key === "temperature_c" ? undefined : "0"} max={key === "oxygen_percent" ? "100" : undefined} value={entries[key] || ""}
        onChange={(event) => setEntries((values) => ({ ...values, [key]: event.target.value }))} />
    </Field>)}</div><p className="text-sm text-slate-500">Record at least one observed measurement. Values are recorded without interpretation.</p>
  </fieldset>;
}

function Fields({ fields }: { fields: Input[] }) {
  return <>{fields.map((entry) => entry.type === "invoice-lines" ? <InvoiceLineFields key={entry.name} name={entry.name} /> :
    entry.type === "observations" ? <ObservationFields key={entry.name} name={entry.name} /> : <Field key={entry.name} label={entry.label || nice(entry.name)}>
    {entry.type === "reference" ? <ReferenceInput key={entry.lookup || entry.name} entry={entry} /> : entry.type === "select" ? <UiSelect name={entry.name} required={entry.required !== false}>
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

function DetailValue({ value }: { value: unknown }) {
  if (value === null || value === undefined) return <>—</>;
  if (Array.isArray(value)) return <ul className="space-y-2">{value.map((entry, index) => <li key={index} className="border-l pl-2"><DetailValue value={entry} /></li>)}</ul>;
  if (typeof value === "object") return <dl className="space-y-2">{Object.entries(value as Record<string, unknown>).map(([key, entry]) => <div key={key}>
    <dt className="font-medium">{nice(key)}</dt><dd className="whitespace-pre-wrap"><DetailValue value={entry} /></dd>
  </div>)}</dl>;
  return <span className="whitespace-pre-wrap">{typeof value === "boolean" ? (value ? "Yes" : "No") : String(value)}</span>;
}

function Details({ row }: { row: Row }) {
  return <dl className="grid gap-3 sm:grid-cols-2">{Object.entries(row).filter(([key]) => key !== "actions" && key !== "instructions").map(([key, value]) =>
    <div key={key} className="min-w-0"><dt className="text-sm text-slate-500">{nice(key)}</dt><dd className="break-words">{
      <DetailValue value={value} />}</dd></div>)}</dl>;
}

export function HealthcareDeliveryWorkspace({ mode }: { mode: Mode }) {
  const administrative = mode === "administration" || mode === "hospital";
  const access = useContext(WorkspaceAccessContext);
  const allowed = canOpenWorkspacePage(`/healthcare/${mode}`, access);
  const writable = allowed && access?.workspace_writable !== false && access?.role !== "AUDITOR";
  const [branch, setBranch] = useState(activeBranchId);
  const [resource, setResource] = useState(mode === "hospital" ? "chart-entries" : mode === "administration" ? "patients" : mode === "integrations" ? "connections" : "asset-activity");
  const [revision, refresh] = useState(0);
  const [number, choosePage] = useState(1);
  const [selected, select] = useState<Row | null>(null);
  const [search, setSearch] = useState("");
  const [patientFilter, setPatientFilter] = useState("");
  const [appointmentsView, setAppointmentsView] = useState("table");
  const [calendarDate, setCalendarDate] = useState(() => new Date().toLocaleDateString("en-CA"));
  const [busy, working] = useState(false);
  const [notice, notify] = useState("");
  const [error, fail] = useState("");
  const query = new URLSearchParams({ branch: branch || "all", page: String(number), search });
  if (mode === "hospital" && patientFilter) query.set("patient", patientFilter);
  if (administrative && resource === "appointments") {
    if (appointmentsView === "queue") query.set("queue", "1");
    if (appointmentsView === "calendar") query.set("date", calendarDate);
  }
  const options = useData<{ branches: { id: string; name: string }[] }>(allowed ? "options?branch=all" : null, 0);
  const modules = useData<{ modules: { key: string; name: string; enabled: boolean; acceptance: string }[]; can_configure: boolean; contact_retention_days: number }>(allowed ? "modules" : null, revision);
  const moduleKey = administrative ? "operations" : mode;
  const enabled = mode === "readiness" || modules.data?.modules.some((row) => row.key === moduleKey && row.enabled);
  const config = configurations[resource];
  const endpoint = resource === "emergency-queue" ? "hospital/emergency" : resource === "clinical-documents" ? "hospital/documents" : administrative && resource !== "grants" ? `administration/${resource}` : config?.path;
  const schema = useData<Schema>(allowed && enabled && administrative && !["grants", "emergency-queue"].includes(resource) ? `${endpoint}?${query}&schema=1` : null, revision);
  const rows = useData<Page>(allowed && enabled && endpoint && mode !== "readiness" && mode !== "intelligence" ? `${endpoint}?${query}` : null, revision);
  const intelligence = useData<Record<string, unknown>>(allowed && enabled && mode === "intelligence" ? `intelligence?${query}` : null, revision);
  const readiness = useData<{ production_ready: boolean; checks: { area: string; configured: boolean; detail: string }[]; validation_order: string[] }>(allowed && mode === "readiness" ? "readiness" : null, revision);
  const hospitalSummary = useData<HospitalSummary>(allowed && enabled && mode === "hospital" ? `hospital/overview?${query}` : null, revision);
  const formFields = schema.data?.fields ?? config?.fields ?? [];
  async function openRecord(row: Row) {
    if (!administrative || ["grants", "emergency-queue"].includes(resource)) { select(row); return; }
    working(true); fail("");
    try {
      const result = await healthcare(`${endpoint}/${row.id}?${query}`);
      select(await result.json());
    } catch (failure) { fail(failure instanceof Error ? failure.message : "This record is unavailable for your current access."); }
    finally { working(false); }
  }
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
      const result = await healthcare(`${path}${path.includes("?") ? "&" : "?"}${query}`);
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
      setBranch(event.target.value); choosePage(1); select(null); setPatientFilter("");
    }}><option value="">All accessible branches</option>{data.branches.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</UiSelect></Field>}</Load>
    <div className="flex flex-wrap gap-4">{(["hospital", "advanced", "integrations", "administration", "intelligence", "readiness"] as Mode[])
      .filter((key) => canOpenWorkspacePage(`/healthcare/${key}`, access)).map((key) => <Link className="underline" href={`/healthcare/${key}`} key={key}>{names[key]}</Link>)}</div>
    <div className="flex flex-wrap gap-4">{([["/invoices", "Supplier invoices and configured OCR"], ["/warehouse", "ERP warehouse and stock movements"],
      ["/hr/attendance", "ERP attendance"], ["/hr/leave", "ERP leave"], ["/hr/payroll", "ERP payroll"]] as const)
      .filter(([href]) => canOpenWorkspacePage(href, access)).map(([href, label]) => <Link className="underline" href={href} key={href}>{label}</Link>)}</div>
    {error && <UiAlert role="alert">{error}</UiAlert>}{notice && <UiAlert role="status">{notice}</UiAlert>}
    {mode !== "readiness" && !enabled && <UiAlert role="status">This optional module is disabled. An organization-wide owner can enable it in Healthcare readiness settings. Clinical role grants remain separate.</UiAlert>}
    {mode === "readiness" && <>
      <WorkspacePanel><WorkspacePanelBody><h2>Module controls</h2><Load state={modules}>{(data) => <><Table headings={["Module", "Enabled", "Acceptance", "Action"]} rows={data.modules.map((row) =>
        [row.name, row.enabled ? "Yes" : "No", nice(row.acceptance), data.can_configure && writable ? <UiButton key={row.key} disabled={busy} onClick={() =>
          void change("modules", { module: row.key, enabled: !row.enabled }, "PATCH")}>{row.enabled ? "Disable" : "Enable"} {row.name}</UiButton> : "Owner configuration required"])} />
        {data.can_configure && writable && <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); void change("modules", { contact_retention_days: Number(new FormData(event.currentTarget).get("days")) }, "PATCH"); }}>
          <Field label="Administrative contact retention hold (days)"><UiInput name="days" type="number" min="1" max="36500" defaultValue={data.contact_retention_days} required /></Field>
          <UiButton disabled={busy}>Save retention hold</UiButton>
          <p>This is an organizational contact-data hold, not a legal retention determination or automatic deletion policy.</p>
        </form>}
      </>}</Load></WorkspacePanelBody></WorkspacePanel>
      <WorkspacePanel><WorkspacePanelBody><h2>Readiness evidence</h2><Load state={readiness}>{(data) => <>
        <p>Production ready: {data.production_ready ? "Yes" : "No"}. A configured service still needs deployment validation.</p>
        <Table headings={["Area", "Configured", "Remaining evidence"]} rows={data.checks.map((row) => [row.area, row.configured ? "Yes" : "No", row.detail])} />
        <ol className="list-decimal space-y-2 pl-5">{data.validation_order.map((item) => <li key={item}>{item}</li>)}</ol>
      </>}</Load></WorkspacePanelBody></WorkspacePanel>
    </>}
    {enabled && mode === "intelligence" && <Load state={intelligence}>{(data) => <>
      <p>{String(data.limitations)}</p>{["demand", "invoice_anomalies", "rejected_claims", "maintenance", "appointment_patterns"].map((key) =>
        <WorkspacePanel key={key}><WorkspacePanelBody><h2>{nice(key)}</h2>
          {(data[key] as Row[])?.length ? <Table headings={Object.keys((data[key] as Row[])[0])} rows={(data[key] as Row[]).map((row) => Object.values(row).map(String))} /> : <p>No qualifying observations.</p>}
        </WorkspacePanelBody></WorkspacePanel>)}
    </>}</Load>}
    {enabled && !["readiness", "intelligence"].includes(mode) && <>
      {mode === "hospital" && <UiAlert>Use staff-entered clinical records and approved local procedures. Signed entries accept new addenda; existing signed content remains unchanged. These workflows await consolidated clinical and end-to-end validation.</UiAlert>}
      {mode === "hospital" && <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>Hospital activity and patient timeline</h2>
        <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault();
          setPatientFilter(String(new FormData(event.currentTarget).get("patient") || "")); choosePage(1); select(null);
        }}><Field label="Patient record ID (optional)"><UiInput name="patient" key={patientFilter} defaultValue={patientFilter}
          pattern="[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}" list="hospital-patient-options" /></Field>
          <datalist id="hospital-patient-options">{schema.data?.fields.find((entry) => entry.name === "patient")?.choices?.map((entry) => <option key={entry.id} value={entry.id}>{entry.label}</option>)}</datalist>
          <UiButton type="submit">Filter hospital records</UiButton>
          {patientFilter && <UiButton type="button" onClick={() => { setPatientFilter(""); choosePage(1); select(null); }}>Clear patient filter</UiButton>}
        </form>
        <Load state={hospitalSummary}>{(data) => <><p>{data.notice}</p>
          <Table headings={["Workflow", "Status", "Records"]} rows={data.metrics.map((row) => [nice(row.resource), nice(row.status), String(row.count)])} />
          {patientFilter && <><h3>Recent patient records</h3><Table headings={["Recorded", "Workflow", "Reference", "Status", "Action"]} rows={data.timeline.map((row) => [
            new Date(row.recorded_at).toLocaleString(), nice(row.resource), row.reference, nice(row.status),
            <UiButton key={row.id} onClick={() => { setResource(row.resource); choosePage(1); select(null); }}>View {nice(row.resource)}</UiButton>,
          ])} /></>}
        </>}</Load>
      </WorkspacePanelBody></WorkspacePanel>}
      <nav aria-label="Workflow sections" className="flex flex-wrap gap-2">{(mode === "hospital" ? hospital : mode === "administration" ? clinical.filter((key) => key !== "grants" || access.role === "OWNER") : mode === "integrations" ? ["connections", "jobs"] : ["asset-activity", "spare-parts", "maintenance-invoices", "budgets", "payables", "telemetry"])
        .map((key) => <UiButton key={key} aria-pressed={resource === key} onClick={() => { setResource(key); choosePage(1); select(null); }}>{nice(key)}</UiButton>)}</nav>
      <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>{nice(resource)}</h2>
        {administrative && <Field label="Search record reference"><UiInput value={search} onChange={(event) => { setSearch(event.target.value); choosePage(1); }} /></Field>}
        {administrative && resource === "appointments" && <div className="flex flex-wrap items-end gap-3">
          <Field label="Appointment view"><UiSelect value={appointmentsView} onChange={(event) => { setAppointmentsView(event.target.value); choosePage(1); select(null); }}>
            <option value="table">All appointments and waiting list</option><option value="queue">Arrived patient queue</option><option value="calendar">Daily calendar</option>
          </UiSelect></Field>
          {appointmentsView === "calendar" && <Field label="Calendar date (workspace service day)"><UiInput type="date" value={calendarDate} onChange={(event) => { setCalendarDate(event.target.value || new Date().toLocaleDateString("en-CA")); choosePage(1); }} /></Field>}
        </div>}
        <Load state={rows}>{(data) => <><Table headings={["Record", "Department", "State", "Action"]} rows={data.results.map((row) =>
          [String(row.reference ?? row.name ?? row.invoice ?? row.code ?? row.id), String(row.department ?? "—"), String(row.status ?? row.kind ?? (row.approved ? "Approved" : "—")),
            <UiButton key={row.id} disabled={busy} onClick={() => void openRecord(row)}>Open {String(row.reference || row.name || row.code || row.asset_name || row.id)}</UiButton>])} />
          {administrative && resource === "appointments" && appointmentsView === "calendar" && <section aria-label="Daily appointment calendar" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {[...data.results].sort((a, b) => String(a.starts_at).localeCompare(String(b.starts_at))).map((row) => <article key={row.id} className="space-y-2 rounded-lg border p-3">
              <h3>{String(row.reference)}</h3><p>{new Date(String(row.starts_at)).toLocaleTimeString()} – {new Date(String(row.ends_at)).toLocaleTimeString()}</p>
              <p>{String(row.status)} · {String(row.department)}</p><UiButton onClick={() => void openRecord(row)}>Open calendar appointment</UiButton>
            </article>)}
          </section>}
          <Pagination data={data} number={number} update={choosePage} /></>}</Load>
        {selected && <section className="space-y-4"><h3>Record details</h3><Details row={selected} />
          {resource === "clinical-documents" && <UiButton onClick={() => void download(`hospital/documents/${selected.id}/download`, String(selected.filename || "clinical-document"))}>Download private clinical document</UiButton>}
          {["patient-invoices", "patient-money"].includes(resource) && ["POSTED", "CREDITED"].includes(selected.status || "") && <UiButton onClick={() => void download(`hospital/${resource}/${selected.id}/document`, "patient-accounting.pdf")}>Download accounting document</UiButton>}
          {resource === "chart-entries" && selected.status === "SIGNED" && <UiButton onClick={() => void download(`hospital/chart-entries/${selected.id}/document`, "signed-clinical-record.pdf")}>Download signed clinical record</UiButton>}
          {resource === "radiology-orders" && selected.status === "VERIFIED" && <UiButton onClick={() => void download(`hospital/radiology-orders/${selected.id}/document`, "verified-radiology-report.pdf")}>Download verified radiology report</UiButton>}
          {resource === "asset-activity" && typeof selected.asset === "string" && <UiButton onClick={() => void download(`assets/${selected.asset}/label`, "asset-label.pdf")}>Download asset QR label</UiButton>}
          {resource === "privacy-requests" && selected.kind === "EXPORT" && selected.status === "COMPLETED" && <UiButton onClick={() => void download(`administration/privacy-requests/${selected.id}/export`, "patient-contact-export.json")}>Download reviewed contact export</UiButton>}
          {resource === "lab-orders" && <div className="flex gap-2">{selected.status === "VERIFIED" && <UiButton onClick={() => void download(`administration/lab-orders/${selected.id}/report`, "verified-result.pdf")}>Download verified laboratory report</UiButton>}
            <UiButton onClick={() => void download(`administration/lab-orders/${selected.id}/report?label=1`, "sample-label.pdf")}>Download sample label</UiButton></div>}
          {writable && (selected.actions ?? []).map((action) => {
            const names = schema.data?.actions[action] ?? [];
            const fields = names.map((name) => ["screening_passed", "compatible"].includes(name) ? { name, type: "select", choices: [{ id: "true", label: "Staff-confirmed pass / compatible" }, { id: "false", label: "Failed / incompatible — blocks release" }] } :
              field(name, name === "result" || name === "content" ? "textarea" : name.endsWith("_at") ? "datetime-local" : name.endsWith("_on") || name.endsWith("_expires") ? "date" : name.endsWith("_email") ? "email" : name === "quantity" || name.endsWith("_amount") ? "number" : "text"));
            return <form key={action} className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
              event.preventDefault(); void change(`${endpoint}/${selected.id}`, { ...values(event.currentTarget, fields), action, version: selected.version }, "PATCH");
            }}><Fields fields={fields} /><UiButton disabled={busy} type="submit">{nice(action)}</UiButton></form>;
          })}
          {writable && resource === "budgets" && !selected.approved && <UiButton disabled={busy} onClick={() => void change(`budgets/${selected.id}`, { version: selected.version }, "PATCH")}>Approve budget as another finance user</UiButton>}
          {writable && resource === "maintenance-invoices" && ["OWNER", "FINANCE"].includes(access.role ?? "") && !selected.supplier_invoice && <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
            event.preventDefault(); void change(`assets/work-orders/${selected.id}/invoice`, { ...values(event.currentTarget, [field("invoice")]), version: selected.version }, "PATCH");
          }}><Fields fields={[{ name: "invoice", label: "Existing Healthcare supplier invoice reference", required: true }]} /><UiButton disabled={busy}>Link maintenance invoice</UiButton></form>}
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
            <p>Remote pulls are read-only. REST/FHIR/DICOMweb use approved-origin transport; SFTP requires approved hosts and pinned host keys. HL7 financial messages and CSV/XLSX exports can be staged. Production interface validation is separate.</p>
            {["ENABLE", "DISABLE", "PULL"].filter((action) => action === "DISABLE" ? selected.enabled : action === "ENABLE" ? !selected.enabled && selected.remote_pull_available : selected.remote_pull_available).map((action) =>
              <UiButton key={action} disabled={busy} onClick={() => void change(`integrations/${selected.id}`, { action, version: selected.version, idempotency_key: crypto.randomUUID() })}>{nice(action)}</UiButton>)}
            <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); const data = new FormData(event.currentTarget);
              data.set("action", "STAGE"); data.set("idempotency_key", crypto.randomUUID()); void change(`integrations/${selected.id}`, data);
            }}><Field label="Stage source financial export"><UiInput name="file" type="file" accept=".csv,.xlsx" required /></Field><UiButton disabled={busy}>Stage financial export</UiButton></form>
            {selected.adapter === "HL7" && <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void change(`integrations/${selected.id}`, {
              action: "STAGE", idempotency_key: crypto.randomUUID(), message: new FormData(event.currentTarget).get("message"),
            }); }}><Fields fields={[{ name: "message", label: "Authorized HL7 financial message", type: "textarea", required: true }]} /><UiButton disabled={busy}>Stage financial transaction segments</UiButton></form>}
            <details><summary>Replace encrypted source credentials</summary><form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
              event.preventDefault(); const data = values(event.currentTarget, [field("bearer_token", "password", false), field("username", "text", false), field("password", "password", false)]);
              void change(`integrations/${selected.id}`, { action: "ROTATE_CREDENTIALS", version: selected.version, credentials: data });
            }}><Fields fields={[field("bearer_token", "password", false), field("username", "text", false), field("password", "password", false)]} /><UiButton disabled={busy}>Replace source credentials</UiButton></form></details>
          </>}
          {writable && resource === "jobs" && ["STAGED", "RETRY"].includes(selected.status ?? "") && <UiButton disabled={busy} onClick={() => void change(`integrations/jobs/${selected.id}`, {})}>Apply staged financial records</UiButton>}
          {writable && resource === "jobs" && ["STAGED", "RETRY", "DEAD_LETTER"].includes(selected.status ?? "") && <>
            <UiButton disabled={busy} onClick={() => void change(`integrations/jobs/${selected.id}`, { action: "DISCARD" })}>Discard unapplied synchronization</UiButton>
            <form className="flex flex-wrap gap-3" onSubmit={(event) => { event.preventDefault(); void change(`integrations/jobs/${selected.id}`, { action: "RETAIN_EXISTING", reference: new FormData(event.currentTarget).get("reference") }); }}>
              <Fields fields={[{ name: "reference", label: "Independent source-conflict review reference", required: true }]} />
              <UiButton disabled={busy}>Retain existing records and apply new records</UiButton>
            </form><p>A different finance reviewer must confirm source-conflict resolution. Existing financial evidence is preserved.</p>
          </>}
          {writable && resource === "grants" && <UiButton disabled={busy} onClick={() => void change(`administration/grants/${selected.id}`, {}, "DELETE")}>Revoke clinical access</UiButton>}
        </section>}
      </WorkspacePanelBody></WorkspacePanel>
      {writable && branch && formFields.length > 0 && (!administrative || resource === "grants" || schema.data?.can_create) &&
        <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2>Add {nice(resource)}</h2>
          <p>Times use your browser&apos;s local timezone. References link existing ERP or authorized administrative records.</p>
          {resource === "patient-invoices" && <p>Enter each service or package below. Another finance user must approve the invoice before it posts.</p>}
          {resource === "medication-administrations" && <p>Quantity uses the dispensed medicine&apos;s ERP base unit. Record actual administration evidence; no dose is calculated. Omitted/refused doses use zero quantity. Witness-required given doses remain pending until a different authorized staff member confirms them.</p>}
          {resource === "blood-units" && <p>The ERP lot must contain exactly one unexpired unit and its batch must equal this blood-unit reference. Screening and compatibility are explicitly recorded by qualified staff; blood groups never trigger automatic compatibility decisions.</p>}
          {resource === "specialist-episodes" && <p>Record the treating practitioner&apos;s plan and local protocol evidence. Another licensed practitioner approves the episode. This workflow records maternity, neonatal, dialysis, oncology and emergency care; it does not calculate treatment.</p>}
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault();
            if (resource === "clinical-documents") { void change(endpoint!, new FormData(event.currentTarget)); return; }
            const data = values(event.currentTarget, formFields);
            if (administrative && resource !== "grants") data.department = new FormData(event.currentTarget).get("department");
            if (resource === "connections") {
              data.credentials = Object.fromEntries(["bearer_token", "username", "password"].filter((key) => data[key]).map((key) => [key, data[key]]));
              delete data.bearer_token; delete data.username; delete data.password;
              const form = new FormData(event.currentTarget); data.mappings = Object.fromEntries(importFields.map((key) => [key, String(form.get(`mapping_${key}`) || key)]));
            }
            void change(endpoint!, data);
          }}>
            {administrative && resource !== "grants" && <Fields fields={[field("department")]} />}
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
