"use client";
import Link from "next/link";
import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { WorkspaceAccessContext } from "@/components/workspace-access-context";
import { UiAlert, UiButton, UiInput, UiSelect } from "@/components/product-ui";
import { canOpenWorkspacePage } from "@/lib/navigation-access";
import { Field, healthcare, Table } from "../workspace";
import { WorkspacePanel, WorkspacePanelBody } from "../workspace-panel";

type Queue = { id: string; code: string; department: string; room: string; practitioner_name: string; active: boolean; paused: boolean; version: number; actions: string[]; can_issue: boolean; can_consult: boolean };
type Ticket = { id: string; token: string; status: string; version: number; patient_reference: string; appointment_reference: string; encounter: string | null; restricted: boolean; waiting_seconds: number; consultation_seconds: number | null; actions: string[] };
type Page<T> = { results: T[]; next: string | null; previous: string | null; count: number };
type Report = { title: string; columns: string[]; rows: (string | number | null)[][] };
const label = (value: string) => value.toLowerCase().replaceAll("_", " ").replace(/^./, (text) => text.toUpperCase());

function useFlowData<T>(path: string | null, revision: number): { data?: T; error?: string; reload: () => Promise<void> } {
  const [state, setState] = useState<{ path: string; data?: T; error?: string }>();
  const desired = useRef(path);
  desired.current = path;
  const controller = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; controller.current?.abort(); }; }, []);
  const reload = useCallback(async () => {
    if (!path) return;
    controller.current?.abort();
    const active = new AbortController();
    controller.current = active;
    const deadline = window.setTimeout(() => active.abort(), 4000);
    try {
      const data = await (await healthcare(path, { signal: active.signal })).json() as T;
      if (mounted.current && desired.current === path && controller.current === active) setState({ path, data });
    } catch (failure) {
      if (mounted.current && desired.current === path && controller.current === active) setState({ path,
        error: failure instanceof Error ? failure.name === "AbortError" ? "Queue connection timed out. Refresh to reconnect." : failure.message : "Unable to refresh queue." });
    } finally { clearTimeout(deadline); }
  }, [path]);
  useEffect(() => { void reload(); return () => controller.current?.abort(); }, [reload, revision]);
  return { ...(state?.path === path ? state : {}), reload };
}

export default function PatientFlowPage() {
  const access = useContext(WorkspaceAccessContext);
  const allowed = canOpenWorkspacePage("/healthcare/flow", access);
  const [revision, refresh] = useState(0);
  const [queuePage, setQueuePage] = useState(1);
  const [queueId, setQueue] = useState("");
  const [ticketPage, setTicketPage] = useState(1);
  const [targetPage, setTargetPage] = useState(1);
  const [history, setHistory] = useState(false);
  const [search, setSearch] = useState("");
  const [arrivalPage, setArrivalPage] = useState(1);
  const [practitionerPage, setPractitionerPage] = useState(1);
  const [practitionerSearch, setPractitionerSearch] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [display, setDisplay] = useState("");
  const [start, setStart] = useState(new Date().toISOString().slice(0, 10));
  const [end, setEnd] = useState(new Date().toISOString().slice(0, 10));
  const [events, setEvents] = useState<{ action: string; reference: string; recorded_at: string }[]>([]);
  const queues = useFlowData<Page<Queue>>(allowed ? `flow/queues?branch=all&page=${queuePage}` : null, revision);
  const queue = queues.data?.results.find((row) => row.id === queueId) ?? queues.data?.results[0];
  const targets = useFlowData<Page<Queue>>(queue ? `flow/queues?branch=all&target_for=${queue.id}&page=${targetPage}` : null, revision);
  const tickets = useFlowData<Page<Ticket>>(queue ? `flow/tickets?branch=all&queue=${queue.id}&page=${ticketPage}${history ? `&history=1&date=${end}` : ""}` : null, revision);
  const arrivals = useFlowData<Page<{ id: string; reference: string }>>(queue?.can_issue ? `flow/arrivals?branch=all&queue=${queue.id}&page=${arrivalPage}&search=${encodeURIComponent(search)}` : null, revision);
  const practitioners = useFlowData<Page<{ id: string; label: string }>>(allowed ? `administration/reference-options?resource=appointments&field=practitioner&branch=all&page=${practitionerPage}&search=${encodeURIComponent(practitionerSearch)}` : null, 0);
  const reportPath = queue ? `flow/reports?branch=all&queue=${queue.id}&start=${start}&end=${end}` : "";
  const reports = useFlowData<Report>(queue ? reportPath : null, 0);
  useEffect(() => { if (!allowed || busy) return; const timer = window.setInterval(() => { if (!document.hidden) refresh((value) => value+1); }, 5000); return () => clearInterval(timer); }, [allowed, busy]);
  async function run(operation: () => Promise<void>) { setBusy(true); setError(""); setNotice(""); try { await operation(); } catch (failure) { setError(failure instanceof Error ? failure.message : "Unable to update queue."); } finally {
    await Promise.all([queues.reload(), tickets.reload(), arrivals.reload(), targets.reload(), reports.reload()]);
    setBusy(false);
  } }
  async function mutate(path: string, body: object) { return (await healthcare(path+"?branch=all", { method: "POST", body: JSON.stringify(body) })).json(); }
  async function queueAction(action: string) {
    if (!queue) return;
    const result = await mutate(`flow/queues/${queue.id}`, { action, version: queue.version });
    if (result.display_token) setDisplay(`${window.location.origin}/portal/healthcare/queue-display#display=${result.display_token}`);
    if (action === "REVOKE_DISPLAY" || action === "CLOSE") setDisplay("");
    setNotice(action === "CALL_NEXT" ? `Called ${result.ticket.token}` : `${label(action)} recorded.`);
  }
  const writable = access?.workspace_writable !== false;
  if (!access) return <p>Loading workspace…</p>;
  if (!allowed) return <UiAlert role="alert">Patient flow is unavailable for your role.</UiAlert>;
  return <main className="mx-auto max-w-7xl space-y-5 px-4 py-6"><header className="space-y-2"><h1 className="text-2xl font-semibold">Patient Flow & Queue Management</h1><p>Routine outpatient coordination · refreshed every five seconds. Emergency priority stays in the clinical triage workflow.</p><Link href="/healthcare/frontdesk" className="underline">Reception and QR check-in</Link></header>
    {error && <UiAlert role="alert">{error}</UiAlert>}{notice && <UiAlert role="status">{notice}</UiAlert>}
    {queues.error && <UiAlert role="alert">{String(queues.error)}</UiAlert>}
    <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2 className="text-lg font-semibold">Department queue</h2>
      <Field label="Queue"><UiSelect value={queue?.id || ""} onChange={(event) => { setQueue(event.target.value); setTicketPage(1); setArrivalPage(1); setDisplay(""); setEvents([]); }}><option value="">Select a queue</option>{queues.data?.results.map((row) => <option key={row.id} value={row.id}>{row.code.toUpperCase()} · {row.department} · {row.room} · {row.practitioner_name}</option>)}</UiSelect></Field>
      <div className="flex flex-wrap gap-2"><UiButton type="button" disabled={queuePage === 1} onClick={() => { setQueuePage((value) => value-1); setQueue(""); }}>Previous queues</UiButton><UiButton type="button" disabled={!queues.data?.next} onClick={() => { setQueuePage((value) => value+1); setQueue(""); }}>Next queues</UiButton><UiButton type="button" onClick={() => refresh((value) => value+1)}>Refresh board</UiButton></div>
      {queue && <><p>{queue.active ? queue.paused ? "Paused" : "Open" : "Closed"} · {queue.can_consult ? "Your doctor console" : "Department coordination"}</p>
        <div className="flex flex-wrap gap-2">{queue.actions.map((action) => <UiButton type="button" key={action} disabled={busy || !writable} onClick={() => void run(() => queueAction(action))}>{label(action)}</UiButton>)}</div>
        {display && <div className="rounded-xl border p-3"><p>This read-only link expires in 24 hours. Rotation invalidates the previous link.</p><a href={display} target="_blank" rel="noreferrer" className="break-all underline">Open waiting-area display</a></div>}
      </>}
    </WorkspacePanelBody></WorkspacePanel>
    {queue && <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2 className="text-lg font-semibold">Live visit board</h2>
      <label className="flex gap-2"><input type="checkbox" checked={history} onChange={(event) => { setHistory(event.target.checked); setTicketPage(1); }} />Show visit history for the report end date</label>
      {tickets.error && <UiAlert role="alert">{String(tickets.error)}</UiAlert>}
      <Table headings={["Token", "Patient registration", "Appointment", "State", "Wait", "Consultation", "Actions"]} rows={(tickets.data?.results || []).map((row) => [row.token, row.restricted ? "Restricted registration / consent" : row.patient_reference, row.appointment_reference || "—", row.status,
        `${Math.floor(row.waiting_seconds/60)} min`, row.consultation_seconds === null ? "—" : `${Math.floor(row.consultation_seconds/60)} min`,
        <div key={row.id} className="min-w-52 space-y-2"><form className="space-y-2" onSubmit={(event) => { event.preventDefault(); const form = event.currentTarget; const values = Object.fromEntries(new FormData(form)); void run(async () => {
          const result = await mutate(`flow/tickets/${row.id}`, { ...values, version: row.version }); setNotice(`${row.token}: ${result.status}`); form.reset(); }); }}>
          <Field label={`Action for ${row.token}`}><UiSelect name="action" required><option value="">Choose action</option>{row.actions.map((action) => <option key={action} value={action}>{label(action)}</option>)}</UiSelect></Field>
          {row.actions.length > 0 && <><Field label={`Reference for ${row.token}`}><UiInput name="reference" maxLength={100} placeholder="Required for skip, restore, transfer or cancel" /></Field>
            <Field label={`Encounter for ${row.token}`}><UiInput name="encounter" defaultValue={row.encounter || ""} placeholder="Optional existing OPD encounter" /></Field>
            <Field label={`Transfer destination for ${row.token}`}><UiSelect name="target"><option value="">Choose another queue</option>{targets.data?.results.map((target) => <option key={target.id} value={target.id}>{target.code.toUpperCase()} · {target.room}</option>)}</UiSelect></Field>
            <UiButton disabled={busy || !writable}>Apply to {row.token}</UiButton></>}
        </form>{!row.restricted && <UiButton type="button" disabled={busy} onClick={() => void run(async () => { const result = await healthcare(`flow/tickets/${row.id}/history?branch=all`); setEvents((await result.json()).results); })}>History {row.token}</UiButton>}</div>])} />
      <div className="flex gap-2"><UiButton type="button" disabled={ticketPage === 1} onClick={() => setTicketPage((value) => value-1)}>Previous tokens</UiButton><UiButton type="button" disabled={!tickets.data?.next} onClick={() => setTicketPage((value) => value+1)}>Next tokens</UiButton></div>
      <div className="flex gap-2"><UiButton type="button" disabled={targetPage === 1} onClick={() => setTargetPage((value) => value-1)}>Previous transfer queues</UiButton><UiButton type="button" disabled={!targets.data?.next} onClick={() => setTargetPage((value) => value+1)}>Next transfer queues</UiButton></div>
      {events.length > 0 && <Table headings={["Action", "Reference", "Recorded"]} rows={events.map((row) => [row.action, row.reference || "—", new Date(row.recorded_at).toLocaleString()])} />}
      <p>Starting reuses an open OPD encounter or creates one through the shared admission rules. Finishing completes the appointment; discharge and billing remain separate. Transfers stay within this department.</p>
    </WorkspacePanelBody></WorkspacePanel>}
    {queue?.can_issue && <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2 className="text-lg font-semibold">Issue a visit token</h2><p>QR and manual arrival issue tokens automatically when a matching queue is configured. Select an already-arrived appointment if its queue was configured later.</p>
      <Field label="Search arrived appointments"><UiInput value={search} onChange={(event) => { setSearch(event.target.value); setArrivalPage(1); }} /></Field>
      <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); void run(async () => { const result = await mutate("flow/tickets", { ...values, queue: queue.id }); setNotice(`Issued ${result.token}`); }); }}>
        <Field label="Arrived appointment"><UiSelect name="appointment" required><option value="">Choose an arrival</option>{arrivals.data?.results.map((row) => <option key={row.id} value={row.id}>{row.reference}</option>)}</UiSelect></Field><UiButton disabled={busy || !writable}>Issue token</UiButton></form>
      <div className="flex gap-2"><UiButton type="button" disabled={arrivalPage === 1} onClick={() => setArrivalPage((value) => value-1)}>Previous arrivals</UiButton><UiButton type="button" disabled={!arrivals.data?.next} onClick={() => setArrivalPage((value) => value+1)}>Next arrivals</UiButton></div>
    </WorkspacePanelBody></WorkspacePanel>}
    <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2 className="text-lg font-semibold">Configure practitioner queue</h2><p>Queue creation requires an administrator grant. Use neutral room labels suitable for a public display.</p>
      <Field label="Find practitioner"><UiInput value={practitionerSearch} onChange={(event) => { setPractitionerSearch(event.target.value); setPractitionerPage(1); }} /></Field>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); void run(async () => { const result = await mutate("flow/queues", values); setQueue(result.id); setQueuePage(1); setNotice("Practitioner queue created."); }); }}>
        <Field label="Queue practitioner"><UiSelect name="practitioner" required><option value="">Choose practitioner</option>{practitioners.data?.results.map((row) => <option key={row.id} value={row.id}>{row.label}</option>)}</UiSelect></Field><Field label="Queue code"><UiInput name="code" maxLength={12} pattern="[A-Za-z][A-Za-z0-9-]{0,11}" required /></Field><Field label="Public room label"><UiInput name="room" maxLength={60} required /></Field><UiButton disabled={busy || !writable}>Create queue</UiButton>
      </form><div className="flex gap-2"><UiButton type="button" disabled={practitionerPage === 1} onClick={() => setPractitionerPage((value) => value-1)}>Previous practitioners</UiButton><UiButton type="button" disabled={!practitioners.data?.next} onClick={() => setPractitionerPage((value) => value+1)}>Next practitioners</UiButton></div>
    </WorkspacePanelBody></WorkspacePanel>
    {queue && <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2 className="text-lg font-semibold">Waiting-time and consultation reports</h2><div className="flex flex-wrap gap-3"><Field label="Report start"><UiInput type="date" value={start} onChange={(event) => setStart(event.target.value)} /></Field><Field label="Report end"><UiInput type="date" value={end} onChange={(event) => setEnd(event.target.value)} /></Field>
      {(["csv", "pdf"] as const).map((output) => <UiButton type="button" key={output} disabled={busy} onClick={() => void run(async () => { const response = await healthcare(reportPath+`&output=${output}`); const url = URL.createObjectURL(await response.blob()); const link = document.createElement("a"); link.href = url; link.download = `patient-flow.${output}`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); })}>Export queue {output.toUpperCase()}</UiButton>)}</div>
      {reports.error && <UiAlert role="alert">{String(reports.error)}</UiAlert>}{reports.data && <><p>{reports.data.title}. Empty averages mean no measured samples.</p><Table headings={reports.data.columns} rows={reports.data.rows.map((row) => row.map((cell) => cell ?? "—"))} /></>}
    </WorkspacePanelBody></WorkspacePanel>}
  </main>;
}


