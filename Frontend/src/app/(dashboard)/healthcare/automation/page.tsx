"use client";

import { useContext, useState } from "react";
import { UiAlert, UiButton, UiInput, UiSelect } from "@/components/product-ui";
import { WorkspaceAccessContext } from "@/components/workspace-access-context";
import { canOpenWorkspacePage } from "@/lib/navigation-access";
import { activeBranchId } from "@/lib/api";
import { Field, Load, Pagination, Table, healthcare, useData } from "../workspace";
import { WorkspacePanel, WorkspacePanelBody } from "../workspace-panel";
import { OverviewHeader } from "../overview";

type Page<T> = { results: T[]; count: number; next: string | null; previous: string | null };
type Rule = { id: number; name: string; department: string; trigger: string; assignee: string; enabled: boolean };
type Task = { id: number; name: string; department: string; source: string; trigger: string; assignee: string; assignee_id: string; due_on: string; status: string; version: number };
type Reviewer = { id: string; email: string; role: string };
type History = { id: string; rule: string; action: string; created_at: string; details: { created?: number; enabled?: boolean } };
const triggers = { REVENUE_EXCEPTION: "Revenue exception detected", MAINTENANCE_DUE: "Maintenance due", CALIBRATION_DUE: "Calibration due",
  CONTRACT_EXPIRING: "Contract expiring", INVOICE_UNMATCHED: "Invoice unmatched", CLAIM_REJECTED: "Claim rejected",
  CLAIM_OVERDUE: "Claim overdue", SETTLEMENT_RECEIVED: "Confirmed settlement received", STOCK_LOW: "Shared stock low",
  BATCH_EXPIRING: "Shared batch expiring", CREDENTIAL_EXPIRING: "Credential expiring", APPOINTMENT_CREATED: "Appointment created",
  SYNC_FAILED: "Synchronization failed", ASSET_BREAKDOWN: "Open asset downtime", WORK_ORDER_OVERDUE: "Work order overdue", PRICE_MISMATCH: "Procurement price mismatch" };

export default function AutomationPage() {
  const access = useContext(WorkspaceAccessContext);
  const allowed = canOpenWorkspacePage("/healthcare/automation", access);
  const [branch, setBranch] = useState(activeBranchId);
  const [revision, refresh] = useState(0);
  const [rulePage, rulesPage] = useState(1);
  const [taskPage, tasksPage] = useState(1);
  const [reviewerPage, reviewersPage] = useState(1);
  const [historyPage, historiesPage] = useState(1);
  const [busy, working] = useState(false);
  const [notice, notify] = useState("");
  const [error, fail] = useState("");
  const [selected, select] = useState<Task | null>(null);
  const query = new URLSearchParams({ branch: branch || "all" });
  const options = useData<{ branches: { id: string; name: string }[]; department_admin?: boolean; membership_id?: string }>(allowed ? "options?branch=all" : null, revision);
  const writable = allowed && access?.workspace_writable !== false && ["OWNER", "FINANCE"].includes(access?.role ?? "");
  const rules = useData<Page<Rule>>(allowed ? `automation?${query}&page=${rulePage}` : null, revision);
  const tasks = useData<Page<Task>>(allowed ? `automation/tasks?${query}&page=${taskPage}` : null, revision);
  const history = useData<Page<History>>(allowed ? `automation/history?${query}&page=${historyPage}` : null, revision);
  const reviewers = useData<Page<Reviewer>>(writable && options.data?.department_admin ? `automation/reviewers?page=${reviewerPage}` : null, revision);

  async function change(path: string, body: object, method = "POST") {
    working(true); notify(""); fail("");
    try {
      const response = await healthcare(`${path}?${query}`, { method, body: JSON.stringify(body) });
      const result = await response.json();
      notify(result.created !== undefined ? `Created ${result.created} review tasks.` : "Saved.");
      refresh((value) => value + 1); select(null);
    } catch (failure) { fail(failure instanceof Error ? failure.message : "The update failed."); }
    finally { working(false); }
  }

  if (!access) return <p>Loading workspace…</p>;
  if (!allowed) return <UiAlert role="alert">Healthcare automation is unavailable for your role.</UiAlert>;
  return <main className="mx-auto max-w-screen-2xl space-y-5 px-4 py-5 sm:px-6">
    <OverviewHeader access={access} section="automation" />
    <Load state={options}>{(data) => <Field label="Branch"><UiSelect value={branch} onChange={(event) => {
      setBranch(event.target.value); rulesPage(1); tasksPage(1); historiesPage(1); select(null);
    }}><option value="">All accessible branches</option>{data.branches.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</UiSelect></Field>}</Load>
    {notice && <UiAlert role="status">{notice}</UiAlert>}
    {error && <UiAlert role="alert">{error}</UiAlert>}
    <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>Review tasks</h2>
      <Load state={tasks}>{(data) => <>
        <Table headings={["Task", "Department", "Reviewer", "Due", "Status", "Source", "Action"]} rows={data.results.map((row) => [
          row.name, row.department, row.assignee, row.due_on, row.status, row.source,
          row.status === "OPEN" && access.workspace_writable !== false && row.assignee_id === options.data?.membership_id
            ? <UiButton key={row.id} onClick={() => select(row)}>Complete {row.name}</UiButton> : "—",
        ])} />
        <Pagination data={data} number={taskPage} update={tasksPage} />
      </>}</Load>
      {selected && <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => {
        event.preventDefault();
        const reference = new FormData(event.currentTarget).get("reference");
        void change(`automation/tasks/${selected.id}`, { version: selected.version, reference }, "PATCH");
      }}><Field label="Completion evidence reference"><UiInput name="reference" required /></Field><UiButton type="submit" disabled={busy}>Complete review task</UiButton></form>}
    </WorkspacePanelBody></WorkspacePanel>
    <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>Automation rules</h2>
      <Load state={rules}>{(data) => <>
        <Table headings={["Rule", "Department", "Trigger", "Reviewer", "Enabled", "Actions"]} rows={data.results.map((row) => [
          row.name, row.department, triggers[row.trigger as keyof typeof triggers], row.assignee, row.enabled ? "Yes" : "No",
          writable ? <div className="flex gap-2" key={row.id}>
            <UiButton disabled={busy || !row.enabled} onClick={() => void change(`automation/${row.id}`, {})}>Run {row.name}</UiButton>
            <UiButton disabled={busy} onClick={() => void change(`automation/${row.id}`, { enabled: !row.enabled }, "PATCH")}>{row.enabled ? "Disable" : "Enable"} {row.name}</UiButton>
          </div> : "—",
        ])} /><Pagination data={data} number={rulePage} update={rulesPage} />
      </>}</Load>
      {writable && branch && <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
        event.preventDefault();
        const data = Object.fromEntries(new FormData(event.currentTarget));
        for (const key of ["minimum_difference", "escalate_to"]) if (!data[key]) delete data[key];
        void change("automation", data);
      }}>
        <Field label="Rule name"><UiInput name="name" required /></Field>
        <Field label="Department code"><UiInput name="department" required /></Field>
        <Field label="Trigger"><UiSelect name="trigger">{Object.entries(triggers).map(([key, value]) => <option key={key} value={key}>{value}</option>)}</UiSelect></Field>
        <Field label="Reviewer membership ID"><UiInput name="assignee" required list="healthcare-reviewers" /></Field>
        <Field label="In-app notification"><UiSelect name="notify"><option value="false">Off</option><option value="true">On</option></UiSelect></Field>
        <Field label="Escalation reviewer membership"><UiInput name="escalate_to" list="healthcare-reviewers" /></Field>
        <Field label="Escalate days after due date"><UiInput name="escalate_after_days" type="number" min="1" max="90" defaultValue="7" /></Field>
        <Field label="Minimum revenue discrepancy"><UiInput name="minimum_difference" type="number" min="0" step="0.01" /></Field>
        <Field label="Prepare authorized report"><UiSelect name="report"><option value="">None</option>
          {["revenue", "exceptions", "assets", "claims", "budgets"].map((id) => <option key={id} value={id}>{id}</option>)}</UiSelect></Field>
        <Field label="Look ahead days"><UiInput name="lookahead_days" type="number" min="0" max="180" defaultValue="0" required /></Field>
        <Field label="Task due in days"><UiInput name="due_days" type="number" min="0" max="90" defaultValue="3" required /></Field>
        <UiButton type="submit" disabled={busy}>Create automation</UiButton>
      </form>}
      {!branch && writable && <p>Select a branch to configure an automation.</p>}
      {writable && options.data?.department_admin && <Load state={reviewers}>{(data) => <>
        <datalist id="healthcare-reviewers">{data.results.map((row) => <option key={row.id} value={row.id}>{row.email} · {row.role}</option>)}</datalist>
        <Pagination data={data} number={reviewerPage} update={reviewersPage} />
      </>}</Load>}
    </WorkspacePanelBody></WorkspacePanel>
    <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>Automation history</h2>
      <Load state={history}>{(data) => <>
        <Table headings={["Recorded", "Rule", "Action", "Outcome"]} rows={data.results.map((row) => [
          new Date(row.created_at).toLocaleString(), row.rule, row.action.replace(/^healthcare\./, "").replaceAll("_", " "),
          row.details.created !== undefined ? `${row.details.created} tasks created` :
            row.details.enabled !== undefined ? (row.details.enabled ? "Enabled" : "Disabled") : "Recorded",
        ])} /><Pagination data={data} number={historyPage} update={historiesPage} />
      </>}</Load>
    </WorkspacePanelBody></WorkspacePanel>
  </main>;
}


