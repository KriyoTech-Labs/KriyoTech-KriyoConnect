"use client";
import { useContext, useState } from "react";
import { WorkspaceAccessContext } from "@/components/workspace-access-context";
import { UiAlert, UiButton, UiInput, UiSelect } from "@/components/product-ui";
import { canOpenWorkspacePage } from "@/lib/navigation-access";
import { Field, Load, Table, Pagination, healthcare, useData } from "../workspace";
import { WorkspacePanel, WorkspacePanelBody } from "../workspace-panel";

type Profile = { id: string; reference: string; department: string; consents: { purpose: string; granted: boolean; expires_on: string | null }[] };
type Appointment = { id: string; patient: string; reference: string; starts_at: string | null; ends_at: string | null; status: string; version: number; follow_up_on: string | null };
type Slot = { practitioner: string; name: string; specialty: string; starts_at: string; ends_at: string };
type Data = { patients: Profile[]; appointments: Appointment[]; verified_reports: { reference: string; patient: string; test: string; result: string; unit: string }[];
  hospital_reports: { id: string; patient: string; kind: string; reference: string; content: string; recorded_at: string }[];
  patient_invoices: { id: string; patient: string; reference: string; status: string; currency: string; total: string; outstanding: string }[];
  patient_transactions: { id: string; patient: string; reference: string; kind: string; currency: string; amount: string; recorded_on: string }[];
  billing: { id: string; patient: string; invoice_reference: string; billed: string; collected: string; outstanding: string }[]; notice: string };
type Slots = { results: Slot[]; count: number; next: string | null; previous: string | null };

export default function PatientPortalPage() {
  const access = useContext(WorkspaceAccessContext);
  const allowed = canOpenWorkspacePage("/healthcare/portal", access);
  const [revision, refresh] = useState(0);
  const [selected, select] = useState("");
  const [slotPage, choosePage] = useState(1);
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const [busy, working] = useState(false);
  const data = useData<Data>(allowed ? "portal?branch=all" : null, revision);
  const patient = data.data?.patients.find((row) => row.id === selected) ?? data.data?.patients[0];
  const slots = useData<Slots>(patient ? `portal/availability?branch=all&patient=${patient.id}&page=${slotPage}` : null, revision);
  const writable = access?.workspace_writable !== false;
  async function change(body: object) {
    working(true); fail(""); notify("");
    try {
      await healthcare("portal?branch=all", { method: "POST", body: JSON.stringify(body) });
      refresh((value) => value+1); notify("Your request was recorded.");
    } catch (failure) { fail(failure instanceof Error ? failure.message : "Your request could not be recorded."); }
    finally { working(false); }
  }
  if (!access) return <p>Loading your account…</p>;
  if (!allowed) return <UiAlert role="alert">This self-service workspace is unavailable for your account.</UiAlert>;
  return <main className="mx-auto max-w-screen-xl space-y-5 px-4 py-5 sm:px-6">
    <h1 className="text-2xl font-semibold">Patient self-service</h1>
    {error && <UiAlert role="alert">{error}</UiAlert>}{notice && <UiAlert role="status">{notice}</UiAlert>}
    <Load state={data}>{(value) => <>
      <p>{value.notice}</p>
      {!value.patients.length && <p>No verified patient profile is linked to your account. Contact the hospital administrator to verify and link your account.</p>}
      {patient && <>
        <Field label="Your patient profile"><UiSelect value={patient.id} onChange={(event) => { select(event.target.value); choosePage(1); }}>
          {value.patients.map((row) => <option key={row.id} value={row.id}>{row.reference} · {row.department}</option>)}
        </UiSelect></Field>
        <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>Your consent decisions</h2>
          <Table headings={["Purpose", "Current decision", "Expires"]} rows={patient.consents.map((row) => [row.purpose, row.granted ? "Granted" : "Not granted", row.expires_on || "—"])} />
          {writable && <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); void change({ ...Object.fromEntries(new FormData(event.currentTarget)), patient: patient.id, action: "CONSENT" }); }}>
            <Field label="Consent purpose"><UiSelect name="purpose">{patient.consents.map(({ purpose }) => <option key={purpose} value={purpose}>{purpose}</option>)}</UiSelect></Field>
            <Field label="Consent decision"><UiSelect name="granted"><option value="false">Do not grant / withdraw</option><option value="true">Grant</option></UiSelect></Field>
            <Field label="Consent expiry"><UiInput type="date" name="expires_on" required /></Field>
            <Field label="Consent decision reference"><UiInput name="reference" required maxLength={100} /></Field>
            <UiButton disabled={busy}>Record your consent decision</UiButton>
          </form>}
        </WorkspacePanelBody></WorkspacePanel>
        <WorkspacePanel><WorkspacePanelBody className="space-y-4"><h2>Appointments</h2>
          <Table headings={["Reference", "Starts", "Ends", "State", "Practitioner follow-up", "Action"]} rows={value.appointments.filter((row) => row.patient === patient.id).map((row) => [
            row.reference, row.starts_at ? new Date(row.starts_at).toLocaleString() : "Waiting list", row.ends_at ? new Date(row.ends_at).toLocaleString() : "—", row.status, row.follow_up_on || "—",
            writable && ["WAITLIST", "BOOKED"].includes(row.status) ? <UiButton key={row.id} disabled={busy} onClick={() => void change({ patient: patient.id, action: "CANCEL", appointment: row.id, version: row.version })}>Cancel {row.reference}</UiButton> : "—",
          ])} />
          <Load state={slots}>{(availability) => <><h3>Practitioner availability</h3>
            <Table headings={["Practitioner", "Specialty", "From", "Until"]} rows={availability.results.map((row) => [row.name, row.specialty, new Date(row.starts_at).toLocaleString(), new Date(row.ends_at).toLocaleString()])} />
            <Pagination data={availability} number={slotPage} update={choosePage} />
            {writable && availability.results.length > 0 && <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
              event.preventDefault(); const fields = Object.fromEntries(new FormData(event.currentTarget));
              void change({ ...fields, patient: patient.id, starts_at: fields.starts_at ? new Date(String(fields.starts_at)).toISOString() : null,
                ends_at: fields.ends_at ? new Date(String(fields.ends_at)).toISOString() : null });
            }}>
              <Field label="Practitioner"><UiSelect name="practitioner">{[...new Map(availability.results.map((row) => [row.practitioner, row])).values()].map((row) => <option key={row.practitioner} value={row.practitioner}>{row.name} · {row.specialty}</option>)}</UiSelect></Field>
              <Field label="Appointment request"><UiSelect name="action"><option value="WAITLIST">Join waiting list</option><option value="BOOK">Book an available interval</option></UiSelect></Field>
              <Field label="Requested start (local time)"><UiInput name="starts_at" type="datetime-local" /></Field>
              <Field label="Requested end (local time)"><UiInput name="ends_at" type="datetime-local" /></Field>
              <UiButton disabled={busy}>Record appointment request</UiButton>
            </form>}
          </>}</Load>
        </WorkspacePanelBody></WorkspacePanel>
        <WorkspacePanel><WorkspacePanelBody><h2>Verified laboratory reports</h2><Table headings={["Report reference", "Test", "Result", "Unit"]}
          rows={value.verified_reports.filter((row) => row.patient === patient.id).map((row) => [row.reference, row.test, row.result, row.unit])} /></WorkspacePanelBody></WorkspacePanel>
        <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2>Released hospital reports</h2>
          {value.hospital_reports.filter((row) => row.patient === patient.id).map((row) => <details key={row.id} className="rounded-lg border p-3">
            <summary>{row.kind === "DISCHARGE" ? "Signed discharge summary" : "Verified radiology report"} · {row.reference}</summary>
            <p className="text-sm text-slate-500">{new Date(row.recorded_at).toLocaleString()}</p><p className="whitespace-pre-wrap">{row.content}</p>
          </details>)}
          <p>Current clinical consent is required. Radiology release also requires current radiology consent.</p>
        </WorkspacePanelBody></WorkspacePanel>
        <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2>Hospital invoices and transactions</h2>
          <Table headings={["Invoice", "State", "Currency", "Total", "Outstanding"]} rows={value.patient_invoices.filter((row) => row.patient === patient.id).map((row) => [row.reference, row.status, row.currency, row.total, row.outstanding])} />
          <Table headings={["Reference", "Kind", "Date", "Currency", "Amount"]} rows={value.patient_transactions.filter((row) => row.patient === patient.id).map((row) => [row.reference, row.kind, row.recorded_on, row.currency, row.amount])} />
        </WorkspacePanelBody></WorkspacePanel>
        <WorkspacePanel><WorkspacePanelBody><h2>Imported billing evidence</h2><p>These amounts came from previously posted source invoices. The patient portal itself does not create charges or move money.</p>
          <Table headings={["Invoice reference", "Billed", "Collected", "Outstanding"]} rows={value.billing.filter((row) => row.patient === patient.id).map((row) => [row.invoice_reference, row.billed, row.collected, row.outstanding])} />
        </WorkspacePanelBody></WorkspacePanel>
      </>}
    </>}</Load>
  </main>;
}
