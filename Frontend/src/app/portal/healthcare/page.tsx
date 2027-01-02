"use client";
import { FormEvent, useEffect, useRef, useState } from "react";
import Image from "next/image";
import QRCode from "qrcode";
import { API_URL } from "@/lib/api";
import { loadRazorpay } from "@/lib/razorpay-checkout";
import DischargeCare from "./discharge-care";

type Profile = { id: string; reference: string; consents: { purpose: string; granted: boolean; expires_on: string | null }[] };
type Appointment = { id: string; reference: string; starts_at: string; ends_at: string; status: string; version: number };
type Invoice = { id: string; reference: string; currency: string; total: string; outstanding: string; status: string; insurer_outstanding?: string };
type Portal = { patients: Profile[]; appointments: Appointment[]; patient_invoices: Invoice[];
  patient_transactions: { id: string; reference: string; amount: string; currency: string }[];
  verified_reports: { reference: string; test: string }[]; hospital_reports: { id: string; kind: string; reference: string }[] };
type Slot = { practitioner: string; name: string; specialty: string; starts_at: string; ends_at: string };
type Messages = { reminders: boolean; messages: { id: string; from_staff: boolean; content: string; created_at: string }[] };
type Payment = { id: string; order_id: string | null; amount: number; currency: string; key_id: string; status: string; ledger_status: string | null };
type FlowTicket = { id: string; token: string; status: string; room: string; paused: boolean; ahead: number | null };
const button = "rounded-xl bg-teal-800 px-4 py-2 text-white disabled:opacity-50";
const input = "block w-full rounded-lg border border-slate-300 bg-white p-2 text-slate-900";
const panel = "space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm";
function fields(event: FormEvent<HTMLFormElement>) { event.preventDefault(); return Object.fromEntries(new FormData(event.currentTarget)); }

export default function PatientFrontDesk() {
  const initialized = useRef(false);
  const [session, setSession] = useState(""); // Patient credentials never enter ERP browser storage.
  const [invitation, setInvitation] = useState("");
  const [branch, setBranch] = useState("");
  const [data, setData] = useState<Portal | null>(null);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [slotPage, setSlotPage] = useState(1);
  const [slotNext, setSlotNext] = useState(false);
  const [messages, setMessages] = useState<Messages | null>(null);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [flow, setFlow] = useState<FlowTicket[]>([]);
  const [flowError, setFlowError] = useState("");
  const [configured, setConfigured] = useState(false);
  const [qr, setQr] = useState<{ image: string; pass: string; expires: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("Appointments");
  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    const fragment = new URLSearchParams(window.location.hash.slice(1));
    setInvitation(fragment.get("invite") || "");
    setBranch(fragment.get("branch") || new URLSearchParams(window.location.search).get("branch") || "");
    if (window.location.hash) window.history.replaceState(null, "", window.location.pathname);
  }, []);
  async function request<T>(path: string, body?: object, method?: string, key = session): Promise<T> {
    const response = await fetch(`${API_URL}/healthcare/frontdesk/${path}`, { method: method || (body ? "POST" : "GET"),
      credentials: "omit", cache: "no-store", headers: { "Content-Type": "application/json", ...(key ? { Authorization: `Patient ${key}` } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}) });
    if (!response.ok) {
      if (response.status === 401 && key) { setSession(""); setData(null); setMessages(null); setPayments([]); setQr(null); }
      const result = await response.json().catch(() => ({}));
      throw new Error(typeof result.detail === "string" ? result.detail : JSON.stringify(result));
    }
    return response.status === 204 ? undefined as T : response.json();
  }
  async function refresh(key = session) {
    const portal = await request<Portal>("portal", undefined, undefined, key); setData(portal);
    const pay = await request<{ configured: boolean; attempts: Payment[] }>("payments", undefined, undefined, key).catch(() => null);
    if (pay) { setConfigured(pay.configured); setPayments(pay.attempts); }
    const comm = await request<Messages>("communications", undefined, undefined, key).catch(() => null); setMessages(comm);
  }
  async function run(operation: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await operation(); } catch (failure) { setError(failure instanceof Error ? failure.message : "Unable to complete this request."); }
    finally { setBusy(false); }
  }
  const patient = data?.patients[0];
  useEffect(() => {
    if (!session || !patient) { setFlow([]); setFlowError(""); return; }
    let mounted = true;
    let pending = false;
    async function update() {
      if (pending) return;
      pending = true;
      try { const result = await request<{ tickets: FlowTicket[] }>("flow"); if (mounted) { setFlow(result.tickets); setFlowError(""); } }
      catch { if (mounted) { setFlow([]); setFlowError("Queue status is unavailable with your current consent or connection."); } }
      finally { pending = false; }
    }
    void update();
    const timer = window.setInterval(() => void update(), 5000);
    return () => { mounted = false; clearInterval(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, patient?.id]);
  useEffect(() => {
    if (!session || !patient) return;
    let current = true;
    request<{ results: Slot[]; next: string | null }>(`availability?patient=${patient.id}&page=${slotPage}`)
      .then((result) => { if (current) { setSlots(result.results); setSlotNext(Boolean(result.next)); } })
      .catch((failure: Error) => { if (current) { setSlots([]); setError(failure.message); } });
    return () => { current = false; };
    // Refresh the directory only when patient, page or patient session changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, patient?.id, slotPage]);
  async function download(kind: string, id: string) {
    const response = await fetch(`${API_URL}/healthcare/frontdesk/documents/${kind}/${id}`, {
      headers: { Authorization: `Patient ${session}` }, credentials: "omit", cache: "no-store" });
    if (!response.ok) throw new Error("This document is unavailable with your current consent and access.");
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a"); link.href = url; link.download = `${kind}.pdf`; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function checkout(attempt: Payment) {
    if (!attempt.order_id) throw new Error("Billing must reconcile this payment attempt before checkout can resume.");
    await loadRazorpay();
    new window.Razorpay!({ key: attempt.key_id, order_id: attempt.order_id, amount: attempt.amount, currency: attempt.currency,
      name: "Hospital patient billing", description: "Patient invoice", theme: { color: "#115e59" },
      modal: { ondismiss: () => setNotice("Payment was closed. You can resume the existing order.") },
      handler: (result) => { void run(async () => {
        await request(`payments/${attempt.id}/verify`, { payment_id: result.razorpay_payment_id, signature: result.razorpay_signature });
        await refresh(); setNotice("Payment captured. Independent hospital finance approval is pending.");
      }); },
    }).open();
  }
  return <main className="min-h-screen break-words bg-slate-50 px-4 py-8 text-slate-900"><div className="mx-auto max-w-5xl space-y-6">
    <header className="rounded-3xl bg-teal-950 p-6 text-white"><p className="text-sm text-teal-200">KriyoHealth · Patient services</p>
      <h1 className="mt-2 text-3xl font-semibold">Patient Digital Front Desk</h1><p className="mt-3">Your appointments, documents, payments and hospital conversations in one place.</p>
      <p className="mt-2 text-sm text-teal-100">For emergencies, contact local emergency services. Messages are reviewed during hospital service hours.</p></header>
    {error && <p role="alert" className="rounded-xl bg-red-50 p-4 text-red-900">{error}</p>}
    {notice && <p role="status" className="rounded-xl bg-teal-50 p-4">{notice}</p>}
    {!session ? <section className={panel}><h2 className="text-xl font-semibold">{invitation ? "Activate patient access" : "Patient sign in"}</h2>
      <p>Registration verifies your identity and sends an email invitation. Contact registration for first access or password recovery.</p>
      <form className="space-y-4" onSubmit={(event) => { const values = fields(event); void run(async () => {
        const result = await request<{ token: string }>("auth", { ...values, branch, invitation, action: invitation ? "ACTIVATE" : "LOGIN" });
        setSession(result.token); setInvitation(""); await refresh(result.token);
      }); }}>
        {!invitation && <><label className="block">Hospital branch code<input className={input} required value={branch} onChange={(event) => setBranch(event.target.value)} /></label>
          <label className="block">Email<input className={input} name="email" type="email" autoComplete="username" required /></label></>}
        <label className="block">{invitation ? "New patient password" : "Patient password"}<input className={input} name="password" type="password" minLength={invitation ? 10 : undefined} maxLength={128} autoComplete={invitation ? "new-password" : "current-password"} required /></label>
        {invitation && <label className="flex gap-2"><input type="checkbox" name="accept_terms" value="true" required />I accept secure patient access and the hospital privacy terms. Care-specific consent is managed separately below.</label>}
        <button className={button} disabled={busy}>{invitation ? "Activate patient access" : "Sign in to patient services"}</button>
      </form></section> : <>
      <div className="flex flex-wrap items-center justify-between gap-3"><p>Patient registration: {patient?.reference || "Loading…"}</p>
        <button className={button} disabled={busy} onClick={() => void run(async () => { await request("session", undefined, "DELETE"); setSession(""); setData(null); setMessages(null); setPayments([]); setQr(null); setSlots([]); })}>Sign out</button></div>
      <nav aria-label="Patient services" className="flex flex-wrap gap-2">{["Appointments", "Care plans", "Documents", "Payments", "Messages", "Consent"].map((name) =>
        <button key={name} type="button" aria-pressed={tab === name} className={tab === name ? button : "rounded-xl border bg-white px-4 py-2"} onClick={() => setTab(name)}>{name}</button>)}</nav>
      {tab === "Appointments" && <section className={panel}><h2 className="text-xl font-semibold">Appointments and check-in</h2>
        <h3 className="font-semibold">Your visit queue</h3>{flowError && <p role="status">{flowError}</p>}
        {flow.map((row) => <article key={row.id} className="rounded-xl border border-teal-200 p-3"><p className="font-semibold">Your token {row.token}</p><p>{row.status} · {row.room}{row.paused ? " · Queue paused" : ""}</p>{row.ahead !== null && <p>{row.ahead} waiting ahead · this is a position, not an estimated waiting time.</p>}</article>)}
        {data?.appointments.map((row) => <article key={row.id} className="space-y-2 border-b pb-4"><p>{row.reference} · {row.status}</p><p>{row.starts_at ? new Date(row.starts_at).toLocaleString() : "Waiting list"}</p>
          {["BOOKED", "WAITLIST"].includes(row.status) && <button className={button} disabled={busy} onClick={() => void run(async () => { await request("portal", { action: "CANCEL", patient: patient?.id, appointment: row.id, version: row.version }); setQr(null); await refresh(); })}>Cancel {row.reference}</button>}
          {row.status === "BOOKED" && <button className={`${button} ml-2`} disabled={busy} onClick={() => void run(async () => { const pass = await request<{ pass: string; expires_at: string }>("check-in", { appointment: row.id });
            setQr({ image: await QRCode.toDataURL(pass.pass), pass: pass.pass, expires: pass.expires_at }); })}>Show check-in QR for {row.reference}</button>}
        </article>)}
        {qr && <figure className="space-y-2"><Image unoptimized src={qr.image} width={220} height={220} alt="One-time appointment check-in QR" /><figcaption>Show reception. Expires {new Date(qr.expires).toLocaleTimeString()}.</figcaption>
          <details><summary>Accessible check-in code</summary><code className="break-all">{qr.pass}</code></details></figure>}
        <h3 className="font-semibold">Book a published appointment</h3>
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => { const values = fields(event); void run(async () => { await request("portal", { ...values, starts_at: new Date(String(values.starts_at)).toISOString(), ends_at: new Date(String(values.ends_at)).toISOString(), action: "BOOK", patient: patient?.id }); await refresh(); setNotice("Your appointment is booked."); }); }}>
          <label>Practitioner<select className={input} name="practitioner" required><option value="">Choose a practitioner</option>{slots.map((row, index) => <option key={`${row.practitioner}-${index}`} value={row.practitioner}>{row.name} · {row.specialty} · {new Date(row.starts_at).toLocaleString()} – {new Date(row.ends_at).toLocaleTimeString()}</option>)}</select></label>
          <label>Appointment start<input className={input} name="starts_at" type="datetime-local" required /></label><label>Appointment end<input className={input} name="ends_at" type="datetime-local" required /></label>
          <button className={button} disabled={busy || !slots.length}>Book appointment</button>
        </form><p className="text-sm">Choose a time within published availability. The hospital checks for conflicting bookings.</p>
        <div className="flex gap-3"><button disabled={slotPage === 1} onClick={() => setSlotPage((value) => value-1)}>Previous availability</button><button disabled={!slotNext} onClick={() => setSlotPage((value) => value+1)}>Next availability</button></div>
      </section>}
      {tab === "Care plans" && <DischargeCare session={session} />}
      {tab === "Documents" && <section className={panel}><h2 className="text-xl font-semibold">Private reports and invoices</h2>
        {data?.verified_reports.map((row) => <p key={row.reference}><button className={button} disabled={busy} onClick={() => void run(() => download("laboratory", row.reference))}>Download laboratory {row.test}</button></p>)}
        {data?.hospital_reports.map((row) => <p key={row.id}><button className={button} disabled={busy} onClick={() => void run(() => download(row.kind.toLowerCase(), row.id))}>Download {row.kind.toLowerCase()} {row.reference}</button></p>)}
        {data?.patient_invoices.map((row) => <p key={row.id}><button className={button} disabled={busy} onClick={() => void run(() => download("invoice", row.id))}>Download invoice {row.reference}</button></p>)}
        {data?.patient_transactions.map((row) => <p key={row.id}><button className={button} disabled={busy} onClick={() => void run(() => download("receipt", row.id))}>Download receipt {row.reference}</button></p>)}
        <p>Only released reports and posted accounting records are available with current consent.</p></section>}
      {tab === "Payments" && <section className={panel}><h2 className="text-xl font-semibold">Invoice payments</h2>
        {!configured && <p>Online payments are not configured. Contact hospital billing.</p>}
        {data?.patient_invoices.map((row) => <article key={row.id} className="space-y-2"><p>{row.reference} · {row.currency} {row.outstanding} outstanding</p>
          {Number(row.insurer_outstanding || 0) > 0 && <p>Insurer payment pending: {row.currency} {row.insurer_outstanding}. This amount is reserved from your online payment.</p>}
          {row.status === "POSTED" && Number(row.outstanding) > 0 && <button className={button} disabled={busy || !configured} onClick={() => void run(async () => {
            const attempt = await request<Payment>("payments", { invoice: row.id, key: crypto.randomUUID() }); await refresh(); await checkout(attempt);
          })}>Pay {row.reference}</button>}</article>)}
        {payments.map((row) => <article key={row.id}><p>Payment {row.id} · {row.status} · Ledger {row.ledger_status || "not posted"}</p>
          {row.status === "READY" && <button className={button} disabled={busy || !configured} onClick={() => void run(() => checkout(row))}>Resume payment</button>}</article>)}
        <p>Provider capture is verified by the server. Hospital finance independently approves ledger posting.</p></section>}
      {tab === "Messages" && <section className={panel}><h2 className="text-xl font-semibold">Messages and reminders</h2>
        <p>This is an administrative channel. For urgent care, call your hospital or emergency services.</p>
        <label className="flex gap-2"><input type="checkbox" checked={messages?.reminders || false} disabled={busy} onChange={(event) => { const enabled = event.target.checked; const previous = messages; setMessages((value) => value ? { ...value, reminders: enabled } : value); void run(async () => { try { await request("communications", { reminders: enabled }); await refresh(); } catch (failure) { setMessages(previous); throw failure; } }); }} />Email me generic appointment reminders (requires communication consent)</label>
        {!messages && <p>Grant communication consent to view and send messages.</p>}
        {messages?.messages.map((row) => <article key={row.id} className="rounded-xl bg-slate-50 p-3"><p className="text-sm">{row.from_staff ? "Hospital team" : "You"} · {new Date(row.created_at).toLocaleString()}</p><p className="whitespace-pre-wrap break-words">{row.content}</p></article>)}
        <form className="space-y-3" onSubmit={(event) => { const values = fields(event); const form = event.currentTarget; void run(async () => { await request("communications", values); form.reset(); await refresh(); setNotice("Your message was sent to the hospital team."); }); }}>
          <label>Message to hospital<textarea className={input} name="content" maxLength={4000} required /></label><button className={button} disabled={busy || !messages}>Send secure message</button></form>
        <button disabled={busy} onClick={() => void run(() => refresh())}>Refresh conversation</button></section>}
      {tab === "Consent" && patient && <section className={panel}><h2 className="text-xl font-semibold">Your consent decisions</h2>
        {patient.consents.map((row) => <p key={row.purpose}>{row.purpose} · {row.granted ? "Granted" : "Not granted"} · {row.expires_on || "No expiry recorded"}</p>)}
        <form className="space-y-3" onSubmit={(event) => { const values = fields(event); void run(async () => { await request("portal", { ...values, action: "CONSENT", patient: patient.id }); await refresh(); setNotice("Consent decision recorded."); }); }}>
          <label>Consent purpose<select className={input} name="purpose">{patient.consents.map((row) => <option key={row.purpose}>{row.purpose}</option>)}</select></label>
          <label>Decision<select className={input} name="granted"><option value="false">Withdraw / decline</option><option value="true">Grant</option></select></label>
          <label>Valid until<input className={input} type="date" name="expires_on" required /></label><label>Decision reference<input className={input} name="reference" maxLength={100} required /></label>
          <button className={button} disabled={busy}>Record consent</button></form></section>}
    </>}
  </div></main>;
}


