"use client";
import { useContext, useState } from "react";
import { WorkspaceAccessContext } from "@/components/workspace-access-context";
import { UiAlert, UiButton, UiInput, UiSelect, UiTextarea } from "@/components/product-ui";
import { canOpenWorkspacePage } from "@/lib/navigation-access";
import { Field, healthcare, useData } from "../workspace";
import { WorkspacePanel, WorkspacePanelBody } from "../workspace-panel";

type Patient = { id: string; reference: string; department: string };
type Message = { id: string; from_staff: boolean; content: string; created_at: string };
export default function StaffFrontDesk() {
  const access = useContext(WorkspaceAccessContext);
  const allowed = canOpenWorkspacePage("/healthcare/frontdesk", access);
  const [patient, setPatient] = useState("");
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, refresh] = useState(0);
  const patients = useData<{ results: Patient[]; next: string | null }>(allowed ? `frontdesk-staff/access?branch=all&page=${page}&search=${encodeURIComponent(search)}` : null, revision);
  const payments = useData<{ attempts: { id: string; invoice_reference: string; order_id: string | null; status: string; ledger_status: string | null }[] }>(allowed && ["OWNER", "FINANCE"].includes(access?.role || "") ? "frontdesk-staff/payments?branch=all" : null, revision);
  const merchant = useData<{ configured: boolean; enabled: boolean; key_id: string }>(allowed && access?.role === "OWNER" ? "frontdesk-staff/payment-configuration?branch=all" : null, revision);
  async function run(operation: () => Promise<void>) { setBusy(true); setError(""); setNotice(""); try { await operation(); } catch (failure) { setError(failure instanceof Error ? failure.message : "Unable to complete request."); } finally { setBusy(false); } }
  const writable = access?.workspace_writable !== false;
  if (!access) return <p>Loading workspace…</p>;
  if (!allowed) return <UiAlert role="alert">Patient front desk is unavailable for your role.</UiAlert>;
  return <main className="mx-auto max-w-6xl space-y-5 px-4 py-6"><h1 className="text-2xl font-semibold">Patient Front Desk</h1>
    <p>Verify identity, welcome patients, and manage secure conversations. Every action requires the patient’s branch and department grant.</p>
    <a href="/portal/healthcare" target="_blank" rel="noreferrer" className="underline">Open patient sign-in</a>
    {error && <UiAlert role="alert">{error}</UiAlert>}{notice && <UiAlert role="status">{notice}</UiAlert>}
    <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2>Patient registration</h2>
      <Field label="Search registrations"><UiInput value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /></Field>
      {patients.error && <UiAlert role="alert">{String(patients.error)}</UiAlert>}
      <Field label="Patient registration"><UiSelect value={patient} onChange={(event) => { setPatient(event.target.value); setMessages([]); }}><option value="">Choose a verified registration</option>{patients.data?.results.map((row) => <option key={row.id} value={row.id}>{row.reference} · {row.department}</option>)}</UiSelect></Field>
      <div className="flex gap-2"><UiButton type="button" disabled={page === 1} onClick={() => setPage((value) => value-1)}>Previous patients</UiButton><UiButton type="button" disabled={!patients.data?.next} onClick={() => setPage((value) => value+1)}>Next patients</UiButton></div>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); void run(async () => { await healthcare("frontdesk-staff/access?branch=all", { method: "POST", body: JSON.stringify({ ...values, patient }) }); setNotice("Patient invitation sent. Existing patient sessions have been revoked."); }); }}>
        <Field label="Verified patient email"><UiInput name="email" type="email" required /></Field><Field label="Identity verification reference"><UiInput name="verification_reference" required maxLength={100} /></Field>
        <label className="flex items-center gap-2"><input type="checkbox" name="identity_verified" value="true" required />I verified this patient&apos;s identity and email.</label>
        <UiButton disabled={busy || !writable || !patient}>Send patient invitation</UiButton>
      </form><p>Password recovery uses a fresh identity check and invitation.</p>
      <UiButton type="button" disabled={busy || !writable || !patient} onClick={() => void run(async () => { await healthcare("frontdesk-staff/access?branch=all", { method: "POST", body: JSON.stringify({ action: "REVOKE", patient }) }); setNotice("Patient access and sessions revoked."); })}>Revoke patient access</UiButton>
    </WorkspacePanelBody></WorkspacePanel>
    <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2>Reception QR check-in</h2><p>Scan the patient’s QR with a keyboard scanner, or paste their accessible check-in code.</p>
      <form className="flex flex-wrap gap-3" onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); void run(async () => { const result = await healthcare("frontdesk-staff/check-in?branch=all", { method: "POST", body: JSON.stringify(values) }); setNotice(`Arrival recorded: ${(await result.json()).reference}`); }); }}>
        <Field label="Patient check-in code"><UiInput name="pass" required maxLength={200} autoComplete="off" /></Field><UiButton disabled={busy || !writable}>Verify and check in</UiButton></form>
    </WorkspacePanelBody></WorkspacePanel>
    <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2>Secure patient messages</h2><p>Administrative messages only. This is not an emergency channel.</p>
      <UiButton type="button" disabled={busy || !patient} onClick={() => void run(async () => { const result = await healthcare(`frontdesk-staff/messages?branch=all&patient=${patient}`); setMessages((await result.json()).messages); })}>Load patient conversation</UiButton>
      {messages.map((row) => <article key={row.id} className="rounded-lg border p-3"><p>{row.from_staff ? "Hospital team" : "Patient"} · {new Date(row.created_at).toLocaleString()}</p><p className="whitespace-pre-wrap break-words">{row.content}</p></article>)}
      <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); const form = event.currentTarget; void run(async () => { await healthcare("frontdesk-staff/messages?branch=all", { method: "POST", body: JSON.stringify({ ...values, patient }) }); form.reset(); const result = await healthcare(`frontdesk-staff/messages?branch=all&patient=${patient}`); setMessages((await result.json()).messages); setNotice("Secure reply sent."); }); }}>
        <Field label="Reply to patient"><UiTextarea name="content" maxLength={4000} required /></Field><UiButton disabled={busy || !writable || !patient}>Send hospital reply</UiButton></form>
    </WorkspacePanelBody></WorkspacePanel>
    {["OWNER", "FINANCE"].includes(access.role || "") && <WorkspacePanel><WorkspacePanelBody className="space-y-3"><h2>Online payment reconciliation</h2>
      {access.role === "OWNER" && merchant.data && <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); void run(async () => { await healthcare("frontdesk-staff/payment-configuration?branch=all", { method: "POST", body: JSON.stringify(values) }); refresh((value) => value+1); setNotice("Patient payment merchant approval updated."); }); }}>
        <p className="sm:col-span-2">Patient checkout is {merchant.data.enabled ? "enabled" : "disabled"}. Only approve a merchant authorized to receive this hospital&apos;s patient payments.</p>
        <Field label="Patient checkout"><UiSelect name="enabled"><option value="false">Disable</option><option value="true">Enable approved merchant</option></UiSelect></Field>
        <Field label="Merchant public key ID"><UiInput name="key_id" defaultValue={merchant.data.key_id} /></Field>
        <Field label="Merchant approval reference"><UiInput name="reference" required maxLength={100} /></Field>
        <label className="flex items-center gap-2"><input type="checkbox" name="merchant_verified" value="true" />I verified that this merchant is authorized for this hospital.</label>
        <UiButton disabled={busy || !writable}>Save patient payment approval</UiButton>
      </form>}
      {payments.error && <UiAlert role="alert">{String(payments.error)}</UiAlert>}
      {payments.data?.attempts.map((row) => <p key={row.id}>{row.id} · {row.invoice_reference} · {row.status} · Ledger {row.ledger_status || "not posted"} · {row.order_id || "Order confirmation needed"}</p>)}
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)); void run(async () => { await healthcare("frontdesk-staff/payments?branch=all", { method: "POST", body: JSON.stringify(values) }); refresh((value) => value+1); setNotice("Provider evidence reconciled. Captured receipts still need independent finance approval in Hospital Management."); }); }}>
        <Field label="Payment attempt"><UiInput name="attempt" required /></Field><Field label="Provider order ID"><UiInput name="order_id" required /></Field><Field label="Provider captured payment ID"><UiInput name="payment_id" /></Field><UiButton disabled={busy || !writable}>Reconcile provider evidence</UiButton></form>
    </WorkspacePanelBody></WorkspacePanel>}
  </main>;
}

