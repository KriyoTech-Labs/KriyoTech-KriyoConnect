"use client";

import Link from "next/link";
import { CalendarClock, CircleAlert, ClipboardList, HeartPulse, Wallet } from "lucide-react";
import { cloneElement, useContext, useEffect, useId, useState, type FormEvent, type ReactElement, type ReactNode } from "react";
import { UiAlert, UiButton, UiH2, UiInput, UiSelect } from "@/components/product-ui";
import { WorkspaceAccessContext } from "@/components/workspace-access-context";
import { activeBranchId, apiFetch } from "@/lib/api";
import { canOpenWorkspacePage } from "@/lib/navigation-access";
import { OverviewContent, OverviewHeader, type Overview } from "./overview";
import overviewStyles from "./overview.module.css";
import assetStyles from "./assets.module.css";
import revenueStyles from "./revenue.module.css";
import { WorkspacePanel as UiCard, WorkspacePanelBody as UiCardContent } from "./workspace-panel";

export type Section = "overview" | "revenue" | "procurement" | "inventory" | "assets" | "import" | "reports" | "settings";
const titles: Record<Section, string> = {
  overview: "Healthcare overview",
  revenue: "Revenue and exceptions",
  procurement: "Healthcare procurement",
  inventory: "Inventory intelligence",
  assets: "Medical assets",
  import: "Import service evidence",
  reports: "Healthcare reports",
  settings: "Department access",
};
const metricNames: Record<string, string> = {
  billed: "Healthcare revenue billed", collected: "Revenue collected", receivables: "Outstanding receivables",
  potential: "Potential revenue leakage", confirmed: "Confirmed revenue leakage", recovered: "Recovered revenue",
  invoiced: "Supplier invoices recorded", valuation: "Tracked inventory valuation", expiring_count: "Expiring lots",
  expired_count: "Expired lots", low_count: "Items below reorder level",
  claim_potential: "Potential insurer shortfalls", claim_confirmed: "Confirmed insurer shortfalls",
  claim_recovered: "Recovered insurer payments",
};
const kinds = ["CONSULTATION", "TREATMENT", "PROCEDURE", "LAB", "PHARMACY", "CONSUMABLE", "ROOM", "EQUIPMENT"];
const codes = ["UNBILLED", "UNAUTHORIZED_DISCOUNT", "UNDERBILLED", "OVERBILLED", "PAYMENT_MISMATCH",
  "TARIFF_VARIANCE", "DUPLICATE_CHARGE", "CLAIM_UNDERPAYMENT", "REFUND_VARIANCE", "RECEIPT_VARIANCE"];
const statuses = ["DETECTED", "UNDER_REVIEW", "CONFIRMED", "FALSE_POSITIVE", "CORRECTION_APPROVED", "RECOVERY_PENDING", "RECOVERED", "CLOSED"];
const label = (value: string) => value.replaceAll("_", " ").toLowerCase().replace(/^./, (character) => character.toUpperCase());
const panel = "space-y-4";
const formLayout = "flex flex-wrap items-end gap-3";

type Options = {
  branches: { id: string; name: string }[];
  currency: string;
  procurement: boolean;
  revenue_write: boolean;
  procurement_write: boolean;
  inventory_write: boolean;
  rule_write: boolean;
  department_admin?: boolean;
  membership_id?: string;
  department_scoped?: boolean;
  departments?: { branch_id: string; department: string }[];
};
type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };
type Exception = {
  id: string; version: number; status: string; label: string; severity: string; code: string; source: string;
  source_id: string; department: string; service_date: string; invoice_reference: string; kind: string;
  expected: string; actual: string; difference: string; recovered_amount: string; actions: string[];
};
type Detail = Exception & {
  history: { status: string; evidence_reference: string; created_at: string }[];
  evidence?: Record<string, string | boolean>;
};
type ReportType = { id: string; title: string };
type Report = { title: string; columns: string[]; rows: (string | number)[][]; truncated: boolean };
type Schedule = { id: number; report: string; interval_days: number; next_run: string; last_run: string | null; ready: boolean };
type DepartmentGrant = { branch: string; department: string };
type DepartmentMember = { id: string; email: string; role: string; restricted: boolean; grants: DepartmentGrant[] };
type Rule = { id: number; code: string; kind: string; source: string; effective_date: string; tolerance: string; severity: string; enabled: boolean };
type Invoice = { id: string; number: string; date: string; department: string; purchase_order: string; amount: string;
  reconciliation: string | null; contract_number?: string };
type InvoiceCandidate = { id: string; invoice_number: string; supplier_name: string };
type Inventory = {
  valuation: string; expired_count: number; expiring_count: number; low_count: number;
  lots: { id: number; batch: string; expiry: string; quantity: string; balance__stock_item__code: string; balance__location__code: string }[];
  low_stock: { id: string; code: string; name: string; available: string; reorder_level: string; suggested: string }[];
};
type StockChoices = {
  locations: { id: string; name: string; location_type: string; parent_id: string; parent__parent_id: string }[];
  items: { id: string; name: string; code: string }[];
};
type MedicalAsset = {
  id: string;
  branch: string;
  department: string;
  name: string;
  category: string;
  manufacturer: string;
  model: string;
  serial_number: string;
  asset_tag: string;
  location: string;
  purchase_value: string;
  warranty_end: string | null;
  amc_end: string | null;
  amc_version: number;
  amc_contract: string | null;
  amc: { contract_number: string; coverage: string; supplier: string; expiry_date: string } | null;
  next_maintenance: string | null;
  next_calibration: string | null;
  status: string;
  due_maintenance: boolean;
  due_calibration: boolean;
};
type AssetOverview = {
  assets: number;
  out_of_service: number;
  overdue_schedules: number;
  open_work_orders: number;
  maintenance_expenditure: string;
};
type AssetAlert = {
  id: string;
  asset: string;
  asset_name: string;
  asset_tag: string;
  department: string;
  kind: string;
  status: string;
  due_date: string;
  days_until_due: number;
};
type AssetWorkOrder = {
  id: string;
  version: number;
  asset: string;
  asset_name: string;
  asset_tag: string;
  kind: string;
  status: string;
  scheduled_date: string;
  completed_date: string | null;
  vendor_name: string;
  reference: string;
  expenditure: string;
};

export async function healthcare(path: string, init: RequestInit = {}) {
  const response = await apiFetch(`/healthcare/${path}`, { cache: "no-store", ...init });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (Array.isArray(body?.contract_checks)) {
      const findings = body.contract_checks.filter((row: { status: string }) => row.status === "FAIL");
      throw new Error(findings.map((row: { message?: string; expected?: string; actual?: string }) =>
        `${row.message || "Contract check failed."}${row.expected ? ` Expected ${row.expected}; received ${row.actual || "none"}.` : ""}`)
        .join(" ") || "The contract does not cover this invoice.");
    }
    const message = body?.detail ?? body?.branch ?? body?.non_field_errors ?? body;
    if (Array.isArray(message) && message.every((part: unknown) => typeof part === "string")) {
      throw new Error(message.join(" "));
    }
    throw new Error(typeof message === "string" ? message : message ? JSON.stringify(message) : `Request failed (${response.status}).`);
  }
  return response;
}

export function useData<T>(path: string | null, revision: number): { data?: T; error?: string } {
  const [state, setState] = useState<{ key: string; data?: T; error?: string }>();
  const key = `${path}:${revision}`;
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    healthcare(path, { signal: controller.signal })
      .then((response) => response.json())
      .then((data: T) => { if (!controller.signal.aborted) setState({ key, data }); })
      .catch((error: Error) => { if (!controller.signal.aborted) setState({ key, error: error.message }); });
    return () => controller.abort();
  }, [path, key]);
  return state?.key === key ? state : {};
}

export function Field({ label: title, children }: {
  label: string;
  children: ReactElement<{ id?: string; "aria-label"?: string }>;
}) {
  const id = useId();
  return <div className="grid gap-1 text-sm font-medium">
    <label htmlFor={id}>{title}</label>
    {cloneElement(children, { id, "aria-label": title })}
  </div>;
}

function TextField({ name, title, type = "text", required = false, pattern }: {
  name: string; title: string; type?: string; required?: boolean; pattern?: string;
}) {
  return <Field label={title}><UiInput name={name} type={type} required={required} pattern={pattern}
    step={type === "number" ? "0.01" : undefined} min={type === "number" ? "0" : undefined} /></Field>;
}

export function Table({ headings, rows }: { headings: string[]; rows: ReactNode[][] }) {
  if (!rows.length) return <p>No records match the current view.</p>;
  return <div className="overflow-x-auto"><table className="w-full text-left text-sm">
    <thead><tr className="border-b">{headings.map((heading) => <th key={heading} scope="col" className="p-3">{heading}</th>)}</tr></thead>
    <tbody>{rows.map((row, i) => <tr key={i} className="border-b">{row.map((cell, j) => <td key={j} className="p-3">{cell}</td>)}</tr>)}</tbody>
  </table></div>;
}

function DepartmentEditor({ member, branches, busy, save }: {
  member: DepartmentMember; branches: Options["branches"]; busy: boolean;
  save: (data: { restricted: boolean; grants: DepartmentGrant[] }) => void;
}) {
  const [restricted, restrict] = useState(member.restricted);
  const [grants, setGrants] = useState(member.grants);
  return <form className={panel} onSubmit={(event) => {
    event.preventDefault();
    save({ restricted, grants: restricted ? grants : [] });
  }}>
    <UiH2>{member.email}</UiH2>
    <Field label="Access mode"><UiSelect value={restricted ? "restricted" : "workspace"} onChange={(event) => restrict(event.target.value === "restricted")}>
      <option value="workspace">All departments in accessible branches</option>
      <option value="restricted">Only assigned departments</option>
    </UiSelect></Field>
    {restricted && <>
      {grants.map((grant, index) => <div className={formLayout} key={index}>
        <Field label={`Grant ${index + 1} branch`}><UiSelect required value={grant.branch} onChange={(event) => {
          setGrants(grants.map((row, rowIndex) => rowIndex === index ? { ...row, branch: event.target.value } : row));
        }}><option value="">Select branch</option>{branches.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</UiSelect></Field>
        <Field label={`Grant ${index + 1} department`}><UiInput required value={grant.department} pattern="[a-zA-Z0-9_-]+" onChange={(event) => {
          setGrants(grants.map((row, rowIndex) => rowIndex === index ? { ...row, department: event.target.value } : row));
        }} /></Field>
        <UiButton type="button" onClick={() => setGrants(grants.filter((_, rowIndex) => rowIndex !== index))}>Remove grant {index + 1}</UiButton>
      </div>)}
      <UiButton type="button" disabled={grants.length >= 100} onClick={() => setGrants([...grants, { branch: "", department: "" }])}>Add grant</UiButton>
      {!grants.length && <p>This member has no department access with an empty grant list.</p>}
    </>}
    <div><UiButton type="submit" disabled={busy}>Save department access</UiButton></div>
  </form>;
}

export function Pagination<T>({ data, number, update }: { data: Page<T>; number: number; update: (value: number) => void }) {
  return <div className="flex items-center gap-3">
    <UiButton type="button" disabled={!data.previous} onClick={() => update(number - 1)}>Previous</UiButton>
    <span>Page {number} · {data.count} records</span>
    <UiButton type="button" disabled={!data.next} onClick={() => update(number + 1)}>Next</UiButton>
  </div>;
}

export function Load<T>({ state, children }: { state: { data?: T; error?: string }; children: (data: T) => ReactNode }) {
  if (state.error) return <UiAlert role="alert">{state.error}</UiAlert>;
  if (!state.data) return <p role="status">Loading…</p>;
  return children(state.data);
}

function Metrics({ values, currency }: { values: Record<string, number | string>; currency: string }) {
  const formatter = new Intl.NumberFormat(undefined, { style: "currency", currency: /^[A-Z]{3}$/.test(currency) ? currency : "INR" });
  const countNames = new Set(["assets", "out_of_service", "overdue_schedules", "open_work_orders", "expiring_count", "expired_count", "low_count"]);
  return <div className={overviewStyles.metrics}>{Object.entries(values).map(([key, value]) =>
    <div className={overviewStyles.metric} key={key}>
      <span className={overviewStyles.metricIcon} data-tone={key.includes("expired") || key.includes("low") ? "amber" : "green"}>
        {key.endsWith("_count") ? <CircleAlert size={18} aria-hidden="true" /> : <Wallet size={18} aria-hidden="true" />}
      </span>
      <dl><dt>{metricNames[key] ?? label(key)}</dt>
        <dd>{key.endsWith("_count") || countNames.has(key) ? value : formatter.format(Number(value))}</dd>
      </dl>
    </div>)}</div>;
}

function AssetMetrics({ data, currency }: { data: AssetOverview; currency: string }) {
  const formatter = new Intl.NumberFormat(undefined, { style: "currency", currency: /^[A-Z]{3}$/.test(currency) ? currency : "INR" });
  const figures = [
    ["Registered assets", data.assets, HeartPulse, "green"],
    ["Out of service", data.out_of_service, CircleAlert, "amber"],
    ["Overdue schedules", data.overdue_schedules, CalendarClock, "amber"],
    ["Open work orders", data.open_work_orders, ClipboardList, "blue"],
    ["Maintenance expenditure", formatter.format(Number(data.maintenance_expenditure)), Wallet, "green"],
  ] as const;
  return <div className={`${overviewStyles.metrics} ${assetStyles.metrics}`}>{figures.map(([title, value, Icon, tone]) =>
    <div className={overviewStyles.metric} key={title}>
      <span className={overviewStyles.metricIcon} data-tone={tone}><Icon size={18} aria-hidden="true" /></span>
      <dl><dt>{title}</dt><dd>{value}</dd></dl>
    </div>)}</div>;
}

function AssetStatus({ children, status }: { children: ReactNode; status: string }) {
  const tone = ["OVERDUE", "EXPIRED", "OUT_OF_SERVICE"].includes(status) ? "red"
    : ["DUE", "IN_PROGRESS"].includes(status) ? "amber"
      : ["RETIRED", "CANCELLED", "OPEN"].includes(status) ? "neutral" : "green";
  return <span className={assetStyles.pill} data-tone={tone}>{children}</span>;
}

function revenueMoney(value: string, currency: string) {
  return new Intl.NumberFormat(undefined, { style: "currency", currency: /^[A-Z]{3}$/.test(currency) ? currency : "INR" })
    .format(Number(value));
}

function ReviewTag({ value }: { value: string }) {
  const tone = value === "HIGH" || value === "DETECTED" ? "amber" : ["RECOVERED", "CLOSED"].includes(value) ? "green" : "neutral";
  return <span className={revenueStyles.tag} data-tone={tone}>{label(value)}</span>;
}

export function HealthcareWorkspace({ section }: { section: Section }) {
  const access = useContext(WorkspaceAccessContext);
  const writable = access?.workspace_writable !== false;
  const assetWritable = writable && ["OWNER", "FINANCE", "STORE"].includes(access?.role ?? "");
  const allowed = canOpenWorkspacePage(section === "overview" ? "/healthcare" : `/healthcare/${section}`, access);
  const [branch, setBranch] = useState(() => activeBranchId());
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [pageNumber, setPageNumber] = useState(1);
  const [rulesPage, setRulesPage] = useState(1);
  const [days, setDays] = useState("30");
  const [assetAlertDays, setAssetAlertDays] = useState("30");
  const [assetAlertPage, setAssetAlertPage] = useState(1);
  const [assetPage, setAssetPage] = useState(1);
  const [workOrderPage, setWorkOrderPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [selected, select] = useState("");
  useEffect(() => {
    if (section !== "revenue" || !selected) return;
    const review = document.getElementById("revenue-review");
    if (!review) return;
    const top = review.getBoundingClientRect().top;
    if (window.matchMedia("(max-width: 1150px)").matches || top < 84 || top > window.innerHeight - 100) {
      review.scrollIntoView({ block: "start" });
    }
  }, [section, selected]);
  const [site, setSite] = useState("");
  const [supplierSearch, setSupplierSearch] = useState("");
  const [reportChoice, setReportChoice] = useState("");
  const [snapshot, setSnapshot] = useState<number | null>(null);
  const [member, setMember] = useState<DepartmentMember | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (section !== "revenue") return;
    const params = new URLSearchParams(window.location.search);
    const exception = params.get("exception");
    if (!exception || !/^[a-f0-9-]{36}$/i.test(exception)) return;
    select(exception);
    const selectedBranch = params.get("branch");
    setBranch(selectedBranch === "all" ? "" : selectedBranch || "");
  }, [section]);
  const options = useData<Options>(allowed ? "options?branch=all" : null, revision);
  const procurement = options.data?.procurement === true;
  const query = new URLSearchParams({ ...filters, branch: branch || "all", page: String(pageNumber) });
  const branchQuery = new URLSearchParams({ branch: branch || "all" });
  const requestPath = (name: string) => `${name}?${branchQuery}`;
  const overview = useData<Overview>(allowed && section === "overview" ? `overview?${query}` : null, revision);
  const exceptions = useData<Page<Exception>>(allowed && section === "revenue" ? `exceptions?${query}` : null, revision);
  const detail = useData<Detail>(allowed && selected && section === "revenue" ? requestPath(`exceptions/${selected}`) : null, revision);
  const rules = useData<Page<Rule>>(allowed && section === "revenue" ? `rules?page=${rulesPage}` : null, revision);
  const invoices = useData<Page<Invoice>>(allowed && section === "procurement" && procurement ? `procurement?${query}` : null, revision);
  const candidates = useData<InvoiceCandidate[]>(allowed && section === "procurement" && procurement && writable && options.data?.procurement_write
    ? `procurement?${branchQuery}&candidates=1&search=${encodeURIComponent(supplierSearch)}` : null, revision);
  const inventory = useData<Inventory>(allowed && section === "inventory" ? `inventory?${branchQuery}&days=${days}` : null, revision);
  const choices = useData<StockChoices>(allowed && branch && section === "inventory" && writable && options.data?.inventory_write
    ? requestPath("inventory/options") : null, revision);
  const assetList = useData<Page<MedicalAsset>>(allowed && section === "assets" ? `assets?${branchQuery}&page=${assetPage}` : null, revision);
  const assetOverview = useData<AssetOverview>(allowed && section === "assets" ? `assets/overview?${branchQuery}` : null, revision);
  const workOrders = useData<Page<AssetWorkOrder>>(allowed && section === "assets" ? `assets/work-orders?${branchQuery}&page=${workOrderPage}` : null, revision);
  const assetAlerts = useData<Page<AssetAlert>>(allowed && section === "assets"
    ? `assets/alerts?${branchQuery}&days=${assetAlertDays}&page=${assetAlertPage}` : null, revision);
  const types = useData<ReportType[]>(allowed && section === "reports" ? "reports" : null, 0);
  const reportId = types.data?.some((row) => row.id === reportChoice) ? reportChoice : types.data?.[0]?.id;
  const reportPath = reportId ? `reports?${query}&report=${reportId}` : null;
  const currentReport = useData<Report>(reportPath, revision);
  const schedules = useData<Schedule[]>(allowed && section === "reports" ? "report-schedules" : null, revision);
  const scheduledReport = useData<Report>(allowed && section === "reports" && snapshot ? `report-schedules/${snapshot}` : null, revision);
  const members = useData<Page<DepartmentMember>>(allowed && section === "settings" && options.data?.department_admin
    ? `department-access?page=${pageNumber}` : null, revision);
  const canSchedule = ["OWNER", "FINANCE", "PURCHASE", "STORE", "HR", "EMPLOYEE"].includes(access?.role ?? "");

  async function change(path: string, method: string, success: string, data?: unknown) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      await healthcare(path, { method, body: data === undefined ? undefined : JSON.stringify(data) });
      setNotice(success);
      setRevision((value) => value + 1);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>, path: string, success: string, upload = false, method = "POST") {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      if (path === "procurement") {
        const invoice = String(form.get("invoice"));
        if (!/^[a-f0-9-]{36}$/i.test(invoice)) throw new Error("Enter an ERP supplier invoice ID.");
        path = `procurement/${invoice}`;
        if (form.get("contract") === "") form.delete("contract");
      }
      if (form.get("next_due_date") === "") form.delete("next_due_date");
      const body = upload ? form : JSON.stringify(Object.fromEntries(form.entries()));
      const response = await healthcare(requestPath(path), { method, body });
      const result = await response.json();
      setNotice(upload ? `Imported ${result.created} records. ${result.replayed} already present. ${result.exceptions} exceptions detected.` : success);
      setRevision((value) => value + 1);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function download(path: string, filename: string) {
    try {
      const response = await healthcare(path);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The download failed.");
    }
  }

  if (!access) return <p role="status">Loading workspace access…</p>;
  if (!allowed) return <UiAlert role="alert">Healthcare access is unavailable for this view.</UiAlert>;
  return <main className="mx-auto max-w-screen-2xl space-y-5 px-4 py-5 sm:px-6">
    <OverviewHeader access={access} section={section} />
    <Load state={options}>{(settings) => <>
      {section !== "settings" && <UiCard><UiCardContent>
        <form className={formLayout} aria-label={section === "overview" ? "Overview filters" : section === "revenue" ? "Exception filters" : undefined} onReset={() => {
          setFilters({}); setPageNumber(1); select("");
        }} onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          setFilters(Object.fromEntries([...data.entries()].filter(([key, value]) => key !== "branch" && value).map(([key, value]) => [key, String(value)])));
          setPageNumber(1); select("");
        }}>
          <Field label="Branch"><UiSelect name="branch" value={branch} onChange={(event) => {
            setBranch(event.target.value); setPageNumber(1); select(""); setSite("");
            setAssetPage(1); setWorkOrderPage(1); setAssetAlertPage(1);
          }}><option value="">All accessible branches</option>
            {settings.branches.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}
          </UiSelect></Field>
          {["overview", "revenue", "procurement", "reports"].includes(section) && reportId !== "inventory" && <>
            {settings.department_scoped ? <Field label="Department code"><UiSelect name="department"><option value="">All accessible departments</option>
              {[...new Set((settings.departments ?? []).filter((row) => !branch || row.branch_id === branch).map((row) => row.department))]
                .sort().map((code) => <option key={code} value={code}>{code}</option>)}</UiSelect></Field>
              : <TextField name="department" title="Department code" pattern="[a-zA-Z0-9_-]+" />}
            <TextField name="start" title="From" type="date" /><TextField name="end" title="To" type="date" />
            {section === "revenue" && <Field label="Status"><UiSelect name="status"><option value="">All statuses</option>
              {statuses.map((status) => <option key={status} value={status}>{label(status)}</option>)}</UiSelect></Field>}
            <UiButton type="submit">Apply filters</UiButton>
            {(section === "overview" || section === "revenue") && Object.keys(filters).length > 0 &&
              <UiButton type="reset">Reset filters</UiButton>}
          </>}
          {section === "inventory" && <Field label="Expiry window"><UiSelect value={days} onChange={(event) => setDays(event.target.value)}>
            {[30, 60, 90, 180].map((day) => <option key={day} value={day}>{day} days</option>)}</UiSelect></Field>}
        </form>
      </UiCardContent></UiCard>}
      {error && <UiAlert role="alert">{error}</UiAlert>}
      {notice && <UiAlert role="status">{notice}</UiAlert>}
      {section === "overview" && <Load state={overview}>{(data) =>
        <OverviewContent data={data} currency={settings.currency} branchQuery={branchQuery.toString()} access={access} />
      }</Load>}
      {section === "assets" && <div className={assetStyles.layout}>
        <Load state={assetOverview}>{(data) => <AssetMetrics data={data} currency={settings.currency} />}</Load>
        <section className={overviewStyles.panel} aria-labelledby="asset-alert-heading">
          <div className={overviewStyles.panelHead}>
            <h2 id="asset-alert-heading">Maintenance, calibration and contract alerts</h2>
            <Field label="Look ahead"><UiSelect value={assetAlertDays} onChange={(event) => {
              setAssetAlertDays(event.target.value);
              setAssetAlertPage(1);
            }}>{[30, 60, 90, 180].map((day) =>
              <option key={day} value={day}>{day} days</option>)}</UiSelect></Field>
          </div>
          <div className={assetStyles.panelBody}><Load state={assetAlerts}>{(data) => <>
            <Table headings={["Asset", "Department", "Alert", "Due date", "Timing"]}
              rows={data.results.map((row) => [
                `${row.asset_name} · ${row.asset_tag}`,
                row.department,
                <AssetStatus key={row.id} status={row.status}>{`${label(row.kind)} · ${label(row.status)}`}</AssetStatus>,
                row.due_date,
                row.days_until_due < 0 ? `${Math.abs(row.days_until_due)} days overdue`
                  : row.days_until_due === 0 ? "Today" : `In ${row.days_until_due} days`,
              ])} />
            <Pagination data={data} number={assetAlertPage} update={setAssetAlertPage} />
          </>}</Load></div>
        </section>
        <section className={overviewStyles.panel} aria-labelledby="asset-register-heading">
          <div className={overviewStyles.panelHead}><h2 id="asset-register-heading">Equipment register</h2></div>
          <div className={assetStyles.panelBody}>
          <Load state={assetList}>{(data) => <><Table headings={["Asset", "Department", "Serial / tag", "Location", "Status", "Maintenance", "AMC coverage"]}
            rows={data.results.map((row) => [
              <div className={assetStyles.identity} key={row.id}><strong>{row.name}</strong>
                {row.manufacturer && <small>{row.manufacturer}</small>}
                <UiButton onClick={() => void download(requestPath(`assets/${row.id}/label`), `asset-${row.asset_tag}.pdf`)}>QR label</UiButton></div>,
              row.department,
              `${row.serial_number} / ${row.asset_tag}`,
              row.location || "—",
              <AssetStatus key={row.id} status={row.status}>{label(row.status)}</AssetStatus>,
              row.due_maintenance || row.due_calibration
                ? <span key={row.id} className="font-semibold">{row.due_maintenance ? "Maintenance due" : "Calibration due"}</span>
                : row.next_maintenance || row.next_calibration
                  ? [row.next_maintenance, row.next_calibration].filter(Boolean).join(" / ")
                  : "No schedule",
              <div key={`amc-${row.id}`} className="space-y-2">
                <p>{row.amc ? `${row.amc.contract_number} · ${row.amc.coverage} · ${row.amc.expiry_date}` : row.amc_end || "No AMC contract"}</p>
                {row.amc && <small>{row.amc.supplier}</small>}
                {writable && ["OWNER", "FINANCE"].includes(access?.role ?? "") && <details>
                  <summary>Manage AMC for {row.asset_tag}</summary>
                  <form className="space-y-2" onSubmit={(event) => {
                    event.preventDefault();
                    const values = Object.fromEntries(new FormData(event.currentTarget));
                    void change(requestPath(`assets/${row.id}/amc`), "PATCH", "AMC link saved.", {
                      version: row.amc_version, contract: values.contract || null, evidence_reference: values.evidence_reference,
                    });
                  }}>
                    <Field label={`AMC contract ID for ${row.asset_tag}`}><UiInput name="contract" defaultValue={row.amc_contract || ""} /></Field>
                    <p>Leave contract ID empty to unlink. Unlinking restores the manually recorded AMC date.</p>
                    <Field label={`AMC evidence for ${row.asset_tag}`}><UiInput name="evidence_reference" required maxLength={100} /></Field>
                    <UiButton type="submit" disabled={busy}>Save AMC for {row.asset_tag}</UiButton>
                  </form>
                </details>}
              </div>,
            ])} /><Pagination data={data} number={assetPage} update={setAssetPage} /></>}</Load>
          {assetWritable && branch && <details className={assetStyles.formPanel}>
            <summary>Add equipment</summary>
            <form className={assetStyles.formFields} onSubmit={(event) => submit(event, "assets", "Medical asset registered.")}>
            <TextField name="department" title="Department code" required />
            <TextField name="name" title="Equipment name" required />
            <TextField name="category" title="Category" required />
            <TextField name="manufacturer" title="Manufacturer" />
            <TextField name="model" title="Model" />
            <TextField name="serial_number" title="Serial number" required />
            <TextField name="asset_tag" title="Asset tag" required />
            <TextField name="location" title="Location" />
            <TextField name="purchase_value" title="Purchase value" type="number" required />
            <TextField name="warranty_end" title="Warranty end" type="date" />
            <TextField name="amc_end" title="AMC end" type="date" />
            <TextField name="next_maintenance" title="Next maintenance" type="date" />
            <TextField name="next_calibration" title="Next calibration" type="date" />
            <Field label="Status"><UiSelect name="status"><option value="ACTIVE">Active</option>
              <option value="OUT_OF_SERVICE">Out of service</option><option value="RETIRED">Retired</option></UiSelect></Field>
            <Field label="Telemetry"><UiSelect name="telemetry_enabled"><option value="false">Disabled</option>
              <option value="true">Enabled</option></UiSelect></Field>
            <UiButton type="submit" disabled={busy}>Register asset</UiButton>
          </form></details>}
          {assetWritable && !branch && <p className={assetStyles.message}>Select a branch to register equipment.</p>}
        </div></section>
        <section className={overviewStyles.panel} aria-labelledby="asset-orders-heading">
          <div className={overviewStyles.panelHead}><h2 id="asset-orders-heading">Maintenance and calibration work orders</h2></div>
          <div className={assetStyles.panelBody}>
          <Load state={workOrders}>{(data) => <><Table headings={["Asset", "Type", "Status", "Scheduled", "Expenditure", "Reference"]}
            rows={data.results.map((row) => [
              `${row.asset_name} · ${row.asset_tag}`, label(row.kind),
              <AssetStatus key={row.id} status={row.status}>{label(row.status)}</AssetStatus>, row.scheduled_date,
              row.expenditure, row.reference || "—",
            ])} /><Pagination data={data} number={workOrderPage} update={setWorkOrderPage} /></>}</Load>
          {assetWritable && <Load state={workOrders}>{(data) => <div className={assetStyles.actionList}>
            {data.results.filter((row) => row.status === "OPEN" || row.status === "IN_PROGRESS").map((row) =>
              <div key={row.id} className={assetStyles.orderAction}>
                <div className={assetStyles.orderHeading}>
                <div><strong>{row.asset_name} · {row.asset_tag}</strong>
                  <small>{label(row.kind)} · {row.reference || row.scheduled_date}</small></div>
                <div className={assetStyles.orderButtons}>
                {row.status === "OPEN" && <UiButton disabled={busy} onClick={() => {
                  void change(requestPath(`assets/work-orders/${row.id}`), "PATCH", "Work order started.", {
                    version: row.version, status: "IN_PROGRESS",
                  });
                }}>Start work</UiButton>}
                <UiButton disabled={busy} onClick={() => {
                  void change(requestPath(`assets/work-orders/${row.id}`), "PATCH", "Work order cancelled.", {
                    version: row.version, status: "CANCELLED",
                  });
                }}>Cancel work order</UiButton>
                </div></div>
                {row.status === "IN_PROGRESS" && <details className={assetStyles.formPanel}>
                  <summary>Record completion</summary>
                  <form className={assetStyles.formFields} onSubmit={(event) => submit(
                    event, `assets/work-orders/${row.id}`, "Work order completed.", false, "PATCH",
                  )}>
                    <input type="hidden" name="version" value={row.version} />
                    <input type="hidden" name="status" value="COMPLETED" />
                    <Field label="Completion date"><UiInput name="completed_date" type="date"
                      defaultValue={new Date().toLocaleDateString("en-CA")} required /></Field>
                    <TextField name="expenditure" title="Final expenditure" type="number" required />
                    {row.kind !== "CORRECTIVE" && <TextField name="next_due_date" title="Next due date" type="date" />}
                    <TextField name="reference" title="Service reference" />
                    <TextField name="notes" title="Completion notes" />
                    <UiButton type="submit" disabled={busy}>Complete work order</UiButton>
                  </form>
                </details>}
              </div>,
            )}
          </div>}</Load>}
          {assetWritable && branch && <Load state={assetList}>{(data) =>
            data.results.length ? <details className={assetStyles.formPanel}>
              <summary>New work order</summary>
              <form className={assetStyles.formFields} onSubmit={(event) => submit(event, "assets/work-orders", "Work order opened.")}>
              <Field label="Asset"><UiSelect name="asset" required><option value="">Select asset</option>
                {data.results.map((row) => <option key={row.id} value={row.id}>{row.name} · {row.asset_tag}</option>)}
              </UiSelect></Field>
              <Field label="Work type"><UiSelect name="kind"><option value="PREVENTIVE">Preventive maintenance</option>
                <option value="CORRECTIVE">Breakdown repair</option><option value="CALIBRATION">Calibration</option></UiSelect></Field>
              <TextField name="scheduled_date" title="Scheduled date" type="date" required />
              <TextField name="vendor_name" title="Service vendor" />
              <TextField name="reference" title="Work reference" />
              <TextField name="notes" title="Work description" />
              <UiButton type="submit" disabled={busy}>Open work order</UiButton>
            </form></details> : <p className={assetStyles.message}>Register an asset before creating a work order.</p>
          }</Load>}
        </div></section>
      </div>}
      {section === "import" && <UiCard><UiCardContent className={panel}>
        <UiH2>Upload service evidence</UiH2>
        <p className="text-sm">Download the template, add source records, then choose a branch and upload the completed file.</p>
        <UiButton onClick={() => download("import", "healthcare-services.csv")}>Download CSV template</UiButton>
        {settings.revenue_write && writable && <form className={formLayout} onSubmit={(event) => submit(event, "import", "", true)}>
          <Field label="CSV or Excel file"><UiInput type="file" name="file" accept=".csv,.xlsx" required /></Field>
          <UiButton type="submit" disabled={busy || !branch}>Import evidence</UiButton>
          {!branch && <p>Select a branch to import evidence.</p>}
        </form>}
        <p>Use one row per service with opaque source and invoice references. Keep patient names and clinical notes out of the file.</p>
      </UiCardContent></UiCard>}
      {section === "revenue" && <div className={revenueStyles.workspace}>
        <div className={revenueStyles.split} data-review={Boolean(selected)}>
          <section className={overviewStyles.panel} aria-labelledby="revenue-queue">
            <div className={overviewStyles.panelHead}>
              <h2 id="revenue-queue">Exception queue</h2>
              {exceptions.data && <span className={revenueStyles.summary}>{exceptions.data.count} matching</span>}
            </div>
            <div className={revenueStyles.body}><Load state={exceptions}>{(data) => <>
              {data.results.length > 0 ? <ul className={revenueStyles.queue}>{data.results.map((row) =>
                <li className={revenueStyles.queueRow} key={row.id} data-selected={selected === row.id}>
                  <div className={revenueStyles.finding}>
                    <CircleAlert aria-hidden="true" size={16} />
                    <div>
                      <strong id={`finding-${row.id}`}>{row.label}</strong>
                      <small>{row.department} · <time dateTime={row.service_date}>{row.service_date}</time></small>
                      <div className={revenueStyles.tags}><ReviewTag value={row.severity} /><ReviewTag value={row.status} /></div>
                    </div>
                  </div>
                  <span className={revenueStyles.amount}>{revenueMoney(row.difference, settings.currency)}</span>
                  <UiButton aria-describedby={`finding-${row.id}`} aria-current={selected === row.id ? "true" : undefined}
                    onClick={() => select(row.id)}>Open</UiButton>
                </li>)}</ul> : <p className={revenueStyles.hint}>No exceptions match these filters.</p>}
              <Pagination data={data} number={pageNumber} update={(value) => { setPageNumber(value); select(""); }} />
            </>}</Load></div>
          </section>
          {selected && <section id="revenue-review" aria-label="Exception review" className={`${overviewStyles.panel} ${revenueStyles.review}`}>
            <Load state={detail}>{(row) => <>
              <div className={overviewStyles.panelHead}>
                <div><h2>{row.label}</h2><div className={revenueStyles.tags}><ReviewTag value={row.severity} /><ReviewTag value={row.status} /></div></div>
                <UiButton onClick={() => select("")}>Close detail</UiButton>
              </div>
              <div className={revenueStyles.body}>
                <dl className={revenueStyles.figures}>
                  {([["Expected", row.expected], ["Actual", row.actual], ["Difference", row.difference], ["Recovered", row.recovered_amount]] as const)
                    .map(([title, value]) => <div key={title}><dt>{title}</dt><dd>{revenueMoney(value, settings.currency)}</dd></div>)}
                </dl>
                <section aria-labelledby="revenue-evidence">
                  <h3 id="revenue-evidence" className={revenueStyles.subheading}>Service evidence</h3>
                  <dl className={revenueStyles.facts}>
                    <div><dt>Service type</dt><dd>{label(row.kind)}</dd></div>
                    <div><dt>Source record</dt><dd>{row.source}/{row.source_id}</dd></div>
                    <div><dt>Invoice reference</dt><dd>{row.invoice_reference || "No invoice reference"}</dd></div>
                    <div><dt>Department</dt><dd>{row.department}</dd></div>
                    {Object.entries(row.evidence ?? {}).map(([key, value]) => <div key={key}><dt>{label(key)}</dt><dd>{String(value)}</dd></div>)}
                  </dl>
                </section>
                {writable && row.actions.length > 0 && <section className={revenueStyles.formPanel} aria-labelledby="revenue-decision">
                  <h3 id="revenue-decision" className={revenueStyles.subheading}>Review decision</h3>
                  <form className={revenueStyles.formFields} onSubmit={(event) => submit(event, `exceptions/${row.id}`, "Decision recorded.")}>
                    <input type="hidden" name="version" value={row.version} />
                    <Field label="Decision"><UiSelect name="status" key={row.version}>
                      {row.actions.map((status) => <option key={status} value={status}>{label(status)}</option>)}</UiSelect></Field>
                    <TextField name="evidence_reference" title="Evidence reference" required />
                    {row.actions.includes("RECOVERED") && <TextField name="recovered_amount" title="Recovery amount" type="number" required />}
                    <UiButton type="submit" disabled={busy}>Record decision</UiButton>
                  </form>
                </section>}
                <section aria-labelledby="revenue-history">
                  <h3 id="revenue-history" className={revenueStyles.subheading}>Review history</h3>
                  {row.history.length > 0 ? <ol className={revenueStyles.history}>{row.history.map((entry, index) =>
                    <li key={`${entry.created_at}-${index}`}>
                      <span><ReviewTag value={entry.status} /></span>
                      <time dateTime={entry.created_at}>{new Date(entry.created_at).toLocaleString()}</time>
                      <code>{entry.evidence_reference}</code>
                    </li>)}</ol> : <p className={revenueStyles.hint}>No review decisions recorded.</p>}
                </section>
              </div>
            </>}</Load>
          </section>}
        </div>
        <section className={overviewStyles.panel} aria-labelledby="revenue-rules">
          <div className={overviewStyles.panelHead}><h2 id="revenue-rules">Rule revisions</h2></div>
          <div className={revenueStyles.body}>
            <Load state={rules}>{(data) => <>
              <Table headings={["Rule", "Service type", "Source", "Effective", "Tolerance", "Severity", "Enabled"]}
                rows={data.results.map((row) => [label(row.code), row.kind || "All", row.source || "All", row.effective_date,
                  revenueMoney(row.tolerance, settings.currency), <ReviewTag key={row.id} value={row.severity} />, row.enabled ? "Yes" : "No"])} />
              <Pagination data={data} number={rulesPage} update={setRulesPage} />
            </>}</Load>
            {writable && settings.rule_write && <details className={revenueStyles.formPanel}>
              <summary>Add rule revision</summary>
              <form className={revenueStyles.formFields} onSubmit={(event) => submit(event, "rules", "Rule revision saved.")}>
                <Field label="Rule"><UiSelect name="code">{codes.map((code) => <option key={code} value={code}>{label(code)}</option>)}</UiSelect></Field>
                <Field label="Service type"><UiSelect name="kind"><option value="">All</option>
                  {kinds.map((kind) => <option key={kind} value={kind}>{label(kind)}</option>)}</UiSelect></Field>
                <TextField name="source" title="Source code" /><TextField name="effective_date" title="Effective date" type="date" required />
                <TextField name="tolerance" title="Amount tolerance" type="number" required />
                <Field label="Severity"><UiSelect name="severity">{["HIGH", "MEDIUM", "LOW"].map((value) => <option key={value} value={value}>{label(value)}</option>)}</UiSelect></Field>
                <Field label="Enabled"><UiSelect name="enabled"><option value="true">Yes</option><option value="false">No</option></UiSelect></Field>
                <UiButton type="submit" disabled={busy}>Save revision</UiButton>
              </form>
            </details>}
          </div>
        </section>
      </div>}
      {section === "procurement" && procurement && <UiCard><UiCardContent className={panel}>
        <UiH2>Supplier invoice reconciliation</UiH2>
        <div className="flex flex-wrap gap-4">
          {([["/invoices", "Supplier invoices"], ["/purchase-orders", "Purchase orders"], ["/grns", "Goods receipts"], ["/reconciliation", "ERP reconciliation"]] as const)
            .filter(([href]) => canOpenWorkspacePage(href, access))
            .map(([href, title]) => <Link key={href} href={href} className="underline">{title}</Link>)}
        </div>
        {writable && settings.procurement_write && <div className={panel}>
          <form className={formLayout} onSubmit={(event) => {
            event.preventDefault();
            setSupplierSearch(String(new FormData(event.currentTarget).get("invoice_search") ?? ""));
          }}>
            <TextField name="invoice_search" title="Invoice number or supplier" />
            <UiButton type="submit">Find ERP invoices</UiButton>
          </form>
          <Load state={candidates}>{(rows) => rows.length > 0 ? <form className={formLayout} onSubmit={(event) => submit(event, "procurement", "Supplier reconciliation run recorded.")}>
            <Field label="ERP supplier invoice"><UiSelect name="invoice" required><option value="">Select invoice</option>
              {rows.map((row) => <option key={row.id} value={row.id}>{row.invoice_number || row.id} · {row.supplier_name}</option>)}
            </UiSelect></Field>
            <TextField name="department" title="Department code" required />
            <TextField name="contract" title="Approved contract ID" />
            <UiButton type="submit" disabled={busy}>Run three-way matching</UiButton>
          </form> : <p>No unassigned ERP invoices found.</p>}</Load>
        </div>}
        <Load state={invoices}>{(data) => <>
          <Table headings={["Invoice", "Date", "Department", "Purchase order", "Amount", "Contract", "Reconciliation", "Action"]}
            rows={data.results.map((row) => [row.number || row.id, row.date, row.department, row.purchase_order, row.amount,
              row.contract_number || "—", row.reconciliation ? label(row.reconciliation) : "Pending",
              writable && settings.procurement_write ? <UiButton key={row.id} disabled={busy} onClick={() =>
                void change(requestPath(`procurement/${row.id}`), "POST", "Supplier reconciliation run recorded.", {
                  department: row.department,
                })}>Recheck invoice {row.number || row.id}</UiButton> : "—",
            ])} />
          <Pagination data={data} number={pageNumber} update={setPageNumber} />
        </>}</Load>
      </UiCardContent></UiCard>}
      {section === "procurement" && !procurement && <UiAlert role="alert">Purchase order and goods receipt matching is unavailable.</UiAlert>}
      {section === "reports" && <>
        <UiCard><UiCardContent className={panel}>
          <UiH2>Report explorer</UiH2>
          <Load state={types}>{(items) => items.length > 0 ? <>
            <Field label="Report"><UiSelect value={reportId} onChange={(event) => { setReportChoice(event.target.value); setSnapshot(null); }}>
              {items.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
            </UiSelect></Field>
            <Load state={currentReport}>{(report) => <>
              <UiH2>{report.title}</UiH2>
              {report.truncated && <UiAlert role="status">Showing 2,000 rows. Narrow the filters to export the report.</UiAlert>}
              <div className="flex flex-wrap gap-2">{(["csv", "pdf"] as const).map((format) =>
                <UiButton key={format} disabled={report.truncated} onClick={() => download(`${reportPath}&export=${format}`, `healthcare-${reportId}.${format}`)}>
                  Export {format.toUpperCase()}
                </UiButton>)}</div>
              <Table headings={report.columns} rows={report.rows} />
            </>}</Load>
            {writable && canSchedule && reportId && <form className={formLayout} onSubmit={(event) => {
              event.preventDefault();
              const interval = new FormData(event.currentTarget).get("interval_days");
              void change("report-schedules", "POST", "Report schedule created.", { report: reportId, interval_days: Number(interval) });
            }}>
              <Field label="Repeat"><UiSelect name="interval_days"><option value="1">Every day</option><option value="7">Every 7 days</option>
                <option value="30">Every 30 days</option></UiSelect></Field>
              <UiButton type="submit" disabled={busy}>Schedule report</UiButton>
              <p>Scheduled reports use your accessible branches and the last 30 days.</p>
            </form>}
          </> : <p>No reports are available for your role.</p>}</Load>
        </UiCardContent></UiCard>
        <UiCard><UiCardContent className={panel}><UiH2>My scheduled reports</UiH2>
          <Load state={schedules}>{(rows) => <Table headings={["Report", "Next run", "Latest report", "Actions"]}
            rows={rows.map((row) => [types.data?.find((type) => type.id === row.report)?.title ?? label(row.report),
              new Date(row.next_run).toLocaleString(), row.ready && row.last_run ? new Date(row.last_run).toLocaleString() : "Waiting",
              <div className="flex flex-wrap gap-2" key={row.id}>
                <UiButton onClick={() => setSnapshot(row.id)} disabled={!row.ready}>Open report</UiButton>
                {writable && <UiButton disabled={busy} onClick={() => {
                  setSnapshot(null);
                  void change(`report-schedules/${row.id}`, "DELETE", "Report schedule removed.");
                }}>Remove schedule</UiButton>}
              </div>])} />}</Load>
          {snapshot && <Load state={scheduledReport}>{(report) => <>
            <UiH2>Latest {report.title.toLowerCase()} snapshot</UiH2>
            <div className="flex flex-wrap gap-2">{(["csv", "pdf"] as const).map((format) =>
              <UiButton key={format} disabled={report.truncated} onClick={() => download(
                `report-schedules/${snapshot}?export=${format}`, `healthcare-scheduled.${format}`,
              )}>Export snapshot {format.toUpperCase()}</UiButton>)}</div>
            <Table headings={report.columns} rows={report.rows} />
          </>}</Load>}
        </UiCardContent></UiCard>
      </>}
      {section === "settings" && (settings.department_admin ? <UiCard><UiCardContent className={panel}>
        <UiH2>Workspace members</UiH2>
        <Load state={members}>{(data) => <>
          <Table headings={["Member", "Role", "Department access", "Grants", "Action"]} rows={data.results.map((row) => [
            row.email, label(row.role), row.restricted ? "Assigned departments" : "Workspace", row.grants.length,
            writable && row.id !== settings.membership_id ? <UiButton key={row.id} onClick={() => setMember(row)}>Edit {row.email}</UiButton> : "—",
          ])} />
          <Pagination data={data} number={pageNumber} update={(number) => { setMember(null); setPageNumber(number); }} />
        </>}</Load>
        {member && writable && <DepartmentEditor key={member.id} member={member} branches={settings.branches} busy={busy} save={(data) => {
          void change(`department-access/${member.id}`, "PUT", "Department access saved.", data);
        }} />}
      </UiCardContent></UiCard> : <UiAlert role="alert">Department access requires an organization-wide owner.</UiAlert>)}
      {section === "inventory" && <Load state={inventory}>{(data) => <>
        <Metrics values={{ valuation: data.valuation, expiring_count: data.expiring_count, expired_count: data.expired_count, low_count: data.low_count }} currency={settings.currency} />
        <UiCard><UiCardContent className={panel}><UiH2>Expiry risk · {days} days</UiH2>
          <Table headings={["Item", "Batch", "Expiry", "Location", "Quantity"]}
            rows={data.lots.map((row) => [row.balance__stock_item__code, row.batch, row.expiry, row.balance__location__code, row.quantity])} />
        </UiCardContent></UiCard>
        <UiCard><UiCardContent className={panel}><UiH2>Low stock</UiH2>
          <Table headings={["Item", "Available", "Reorder level", "Suggested quantity"]}
            rows={data.low_stock.map((row) => [`${row.code} · ${row.name}`, row.available, row.reorder_level, row.suggested])} />
        </UiCardContent></UiCard>
        {writable && settings.inventory_write && <UiCard><UiCardContent className={panel}><UiH2>Pick by earliest expiry</UiH2>
          {!branch ? <p>Select a branch to pick inventory.</p> : <Load state={choices}>{(stock) =>
            <form className={formLayout} onSubmit={(event) => submit(event, "inventory", "Stock picked into the ERP packing area.")}>
              <Field label="Warehouse"><UiSelect name="site" value={site} onChange={(event) => setSite(event.target.value)} required>
                <option value="">Select warehouse</option>
                {stock.locations.filter((row) => row.location_type === "WAREHOUSE").map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}
              </UiSelect></Field>
              <Field label="Item"><UiSelect name="item" required><option value="">Select item</option>
                {stock.items.map((row) => <option key={row.id} value={row.id}>{row.code} · {row.name}</option>)}</UiSelect></Field>
              {["packing", "staging"].map((type) => <Field key={type} label={label(type)}>
                <UiSelect name={type} key={site + type} required><option value="">Select location</option>
                  {stock.locations.filter((row) => row.location_type === type.toUpperCase() &&
                    (row.parent_id === site || row.parent__parent_id === site)).map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}
                </UiSelect>
              </Field>)}
              <TextField name="quantity" title="Quantity" required /><TextField name="reference" title="Work reference" required />
              <UiButton type="submit" disabled={busy}>Create and pick work order</UiButton>
            </form>}
          </Load>}
        </UiCardContent></UiCard>}
      </>}</Load>}
    </>}</Load>
  </main>;
}
