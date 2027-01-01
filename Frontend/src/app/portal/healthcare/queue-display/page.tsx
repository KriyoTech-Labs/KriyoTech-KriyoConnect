"use client";
import { useEffect, useRef, useState } from "react";
import { API_URL } from "@/lib/api";
type Board = { paused: boolean; waiting: number; serving: { token: string; room: string; status: string }[]; refreshed_at: string };

export default function QueueDisplayPage() {
  const initialized = useRef(false);
  const [credential, setCredential] = useState("");
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState("Opening read-only display…");
  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    const raw = new URLSearchParams(window.location.hash.slice(1)).get("display") || "";
    if (window.location.hash) window.history.replaceState(null, "", window.location.pathname);
    setCredential(raw);
    if (!raw) setError("Open a current display link issued by hospital staff.");
  }, []);
  useEffect(() => {
    if (!credential) return;
    let mounted = true;
    let pending = false;
    let controller: AbortController | null = null;
    async function update() {
      if (pending) return;
      pending = true;
      controller = new AbortController();
      const timeout = window.setTimeout(() => controller?.abort(), 8000);
      try {
        const response = await fetch(`${API_URL}/healthcare/flow/display`, { headers: { Authorization: `QueueDisplay ${credential}` },
          credentials: "omit", cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error("Unavailable");
        const data = await response.json() as Board;
        if (mounted) { setBoard(data); setError(""); }
      } catch { if (mounted) { setBoard(null); setError("Queue information unavailable. Ask reception to check the display connection or renew its link."); } }
      finally { clearTimeout(timeout); pending = false; }
    }
    void update();
    const timer = window.setInterval(() => void update(), 5000);
    return () => { mounted = false; clearInterval(timer); controller?.abort(); };
  }, [credential]);
  return <main className="min-h-screen bg-slate-950 p-5 text-white sm:p-10"><div className="mx-auto max-w-6xl space-y-8">
    <header><p className="text-teal-300">Hospital waiting area</p><h1 className="mt-2 text-3xl font-semibold sm:text-5xl">Visit tokens</h1><p className="mt-3">Please attend reception if you need assistance.</p></header>
    {error && <p role="status" className="rounded-2xl border border-slate-600 p-6 text-xl">{error}</p>}
    {board && <><div className="flex flex-wrap justify-between gap-3 text-xl"><p>{board.paused ? "Queue paused — please wait" : "Now serving"}</p><p>Waiting: {board.waiting}</p></div>
      <div className="grid gap-5 md:grid-cols-2">{board.serving.map((row) => <article key={row.token} className="space-y-4 rounded-3xl border border-teal-700 bg-teal-950 p-6"><h2 className="break-all text-4xl font-bold sm:text-6xl">{row.token}</h2><p className="break-words text-3xl">{row.room}</p><p className="text-xl">{row.status === "CALLED" ? "Please proceed to the room" : "In consultation"}</p></article>)}</div>
      {!board.serving.length && <p className="rounded-2xl border border-slate-700 p-6 text-2xl">Please wait for your token to be called.</p>}
      <p className="text-sm text-slate-300">Updated {new Date(board.refreshed_at).toLocaleTimeString()} · refreshes every five seconds</p></>}
  </div></main>;
}
