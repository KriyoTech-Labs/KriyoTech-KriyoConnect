"use client";
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Paper,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { PlatformSLASettings } from "./platform-sla-settings";
import { PlatformSupportAttachments } from "./platform-support-attachments";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
type Ticket = {
  id: string;
  subject: string;
  status: string;
  priority: string;
  tenant_id: string;
  resolution_due_at: string | null;
  assigned_to?: number | null;
  satisfaction?: number | null;
  messages_next_cursor?: string | null;
  events?: {
    id: number;
    kind: string;
    before_status: string;
    after_status: string;
    created_at: string;
  }[];
  events_next_before?: number | null;
  messages?: {
    id: number;
    body: string;
    internal: boolean;
    created_at: string;
  }[];
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformTickets({
  customer = false,
  initialQuery = "",
  organization = "",
}: {
  customer?: boolean;
  initialQuery?: string;
  organization?: string;
}) {
  const identity = usePlatformIdentity(),
    canRead = customer || !!identity?.capabilities.includes("support.read"),
    canManage = customer || !!identity?.capabilities.includes("support.manage");
  const [assignees, setAssignees] = useState<{ id: number; name: string }[]>(
    [],
  );
  const [assignee, setAssignee] = useState<number | "">("");
  const [rating, setRating] = useState(0);
  useEffect(() => {
    if (customer || !canRead) return;
    const controller = new AbortController();
    apiFetch("/platform/support-assignees", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setAssignees(data);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [customer, canRead]);
  const base = customer ? "/support/tickets" : "/platform/tickets";
  const [rows, setRows] = useState<Ticket[]>([]),
    [count, setCount] = useState(0),
    [page, setPage] = useState(1),
    [revision, setRevision] = useState(0);
  const [error, setError] = useState(""),
    [selected, setSelected] = useState<Ticket | null>(null),
    [create, setCreate] = useState(false),
    [busy, setBusy] = useState(false);
  const [subject, setSubject] = useState(""),
    [tenant, setTenant] = useState(organization),
    [body, setBody] = useState(""),
    [reason, setReason] = useState("");
  const [status, setStatus] = useState("OPEN"),
    [priority, setPriority] = useState("NORMAL"),
    [internal, setInternal] = useState(false);
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    setError("");
    apiFetch(
      `${base}?page=${page}&q=${encodeURIComponent(initialQuery)}&tenant_id=${encodeURIComponent(organization)}`,
      {
        signal: controller.signal,
        cache: "no-store",
      },
    )
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) {
          setRows(data.results);
          setCount(data.count);
        }
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [base, page, revision, canRead, initialQuery, organization]);
  async function open(ticket: Ticket) {
    try {
      const data = await read(
        await apiFetch(`${base}/${ticket.id}`, { cache: "no-store" }),
      );
      setSelected(data);
      setStatus(data.status);
      setAssignee(data.assigned_to || "");
      setRating(data.satisfaction || 0);
      setBody("");
      setReason("");
      setInternal(false);
      setError("");
    } catch (reason) {
      setError((reason as Error).message);
    }
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      const payload = create
        ? { subject, tenant_id: tenant || undefined, body, priority }
        : customer
          ? { body: body || undefined, satisfaction: rating || undefined }
          : {
              assigned_to: assignee || null,
              status,
              body: body || undefined,
              internal,
              reason,
            };
      await read(
        await apiFetch(create ? base : `${base}/${selected?.id}`, {
          method: create ? "POST" : "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }),
      );
      setCreate(false);
      setSelected(null);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function loadOlder() {
    if (!selected?.messages_next_cursor || busy) return;
    const ticket = selected;
    setBusy(true);
    try {
      const data: Ticket = await read(
        await apiFetch(
          `${base}/${ticket.id}?messages_cursor=${encodeURIComponent(ticket.messages_next_cursor!)}`,
          { cache: "no-store" },
        ),
      );
      setSelected((current) =>
        current?.id === ticket.id
          ? {
              ...current,
              messages: [
                ...(current.messages || []),
                ...(data.messages || []).filter(
                  (message) =>
                    !current.messages?.some(
                      (existing) => existing.id === message.id,
                    ),
                ),
              ],
              messages_next_cursor: data.messages_next_cursor,
            }
          : current,
      );
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function loadOlderEvents() {
    if (!selected?.events_next_before || busy) return;
    const ticket = selected;
    setBusy(true);
    try {
      const data: Ticket = await read(
        await apiFetch(
          `${base}/${ticket.id}?events_before=${ticket.events_next_before}`,
          { cache: "no-store" },
        ),
      );
      setSelected((current) =>
        current?.id === ticket.id
          ? {
              ...current,
              events: [
                ...(current.events || []),
                ...(data.events || []).filter(
                  (event) =>
                    !current.events?.some(
                      (existing) => existing.id === event.id,
                    ),
                ),
              ],
              events_next_before: data.events_next_before,
            }
          : current,
      );
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">
        Customer support read permission is required.
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Customer support</Typography>
      {!customer && canManage && <PlatformSLASettings />}
      <Alert severity="info">
        Tickets are separate from support access to business records. Do not
        include passwords, payment credentials or patient records. SLA deadlines
        appear only when a policy has been configured.
      </Alert>
      {error && !selected && !create && <Alert severity="error">{error}</Alert>}
      {canManage && (
        <Button
          variant="contained"
          onClick={() => {
            setCreate(true);
            setSubject("");
            setBody("");
            setError("");
          }}
        >
          Create support ticket
        </Button>
      )}
      {rows.map((ticket) => (
        <Paper key={ticket.id} sx={{ p: 3 }}>
          <Typography variant="h6">{ticket.subject}</Typography>
          <Typography>
            {ticket.status} · {ticket.priority} · Resolution due{" "}
            {ticket.resolution_due_at || "Not configured"}
          </Typography>
          <Button onClick={() => void open(ticket)}>Open conversation</Button>
        </Paper>
      ))}
      {!rows.length && !error && (
        <Typography>No support tickets found.</Typography>
      )}
      <Stack direction="row">
        <Typography>
          {count} tickets · Page {page}
        </Typography>
        <Button
          disabled={page <= 1}
          onClick={() => setPage((value) => value - 1)}
        >
          Previous
        </Button>
        <Button
          disabled={page * 25 >= count}
          onClick={() => setPage((value) => value + 1)}
        >
          Next
        </Button>
      </Stack>
      <Dialog
        open={create || !!selected}
        onClose={() => {
          if (!busy) {
            setCreate(false);
            setSelected(null);
          }
        }}
        fullWidth
        maxWidth="md"
      >
        <DialogTitle>
          {create ? "Create support ticket" : selected?.subject}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {create ? (
              <>
                {!customer && (
                  <TextField
                    label="Organization ID"
                    value={tenant}
                    onChange={(event) => setTenant(event.target.value)}
                  />
                )}
                <TextField
                  label="Subject"
                  value={subject}
                  onChange={(event) => setSubject(event.target.value)}
                />
                <TextField
                  select
                  label="Priority"
                  value={priority}
                  onChange={(event) => setPriority(event.target.value)}
                >
                  {["NORMAL", "HIGH", "CRITICAL"].map((value) => (
                    <MenuItem key={value} value={value}>
                      {value}
                    </MenuItem>
                  ))}
                </TextField>
              </>
            ) : (
              <>
                <Typography variant="h6">Resolution timeline</Typography>
                {!selected?.events?.length && (
                  <Typography>
                    No recorded lifecycle events. Older tickets may predate
                    event tracking.
                  </Typography>
                )}
                {selected?.events?.map((event) => (
                  <Typography key={event.id}>
                    {event.created_at} · {event.kind.replaceAll("_", " ")}
                    {event.after_status
                      ? ` · ${event.before_status ? `${event.before_status} → ` : ""}${event.after_status}`
                      : ""}
                  </Typography>
                ))}
                {selected?.events_next_before && (
                  <Button
                    disabled={busy}
                    onClick={() => void loadOlderEvents()}
                  >
                    Load older timeline events
                  </Button>
                )}
                <Typography variant="h6">Conversation</Typography>
                {selected && (
                  <PlatformSupportAttachments
                    key={selected.id}
                    base={base}
                    ticket={selected.id}
                    customer={customer}
                    canManage={canManage}
                    closed={selected.status === "CLOSED"}
                  />
                )}
                {selected?.messages
                  ?.filter((message) => !customer || !message.internal)
                  .map((message) => (
                    <Paper key={message.id} variant="outlined" sx={{ p: 2 }}>
                      <Typography variant="caption">
                        {message.internal
                          ? "Internal staff note"
                          : "Public reply"}{" "}
                        · {message.created_at}
                      </Typography>
                      <Typography sx={{ whiteSpace: "pre-wrap" }}>
                        {message.body}
                      </Typography>
                    </Paper>
                  ))}
                {selected?.messages_next_cursor && (
                  <Button disabled={busy} onClick={() => void loadOlder()}>
                    Load older messages
                  </Button>
                )}
                {!customer && canManage && (
                  <TextField
                    select
                    label="Assigned support agent"
                    value={assignee}
                    onChange={(event) =>
                      setAssignee(
                        event.target.value ? Number(event.target.value) : "",
                      )
                    }
                  >
                    <MenuItem value="">Unassigned</MenuItem>
                    {assignees.map((row) => (
                      <MenuItem key={row.id} value={row.id}>
                        {row.name}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
                {!customer && canManage && (
                  <TextField
                    select
                    label="Ticket status"
                    value={status}
                    onChange={(event) => setStatus(event.target.value)}
                  >
                    {[
                      "OPEN",
                      "IN_PROGRESS",
                      "WAITING",
                      "RESOLVED",
                      "CLOSED",
                    ].map((value) => (
                      <MenuItem key={value} value={value}>
                        {value}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              </>
            )}
            {customer &&
              selected &&
              ["RESOLVED", "CLOSED"].includes(selected.status) && (
                <TextField
                  select
                  label="Satisfaction rating"
                  value={rating}
                  onChange={(event) => setRating(Number(event.target.value))}
                >
                  <MenuItem value={0}>Not rated</MenuItem>
                  {[1, 2, 3, 4, 5].map((value) => (
                    <MenuItem key={value} value={value}>
                      {value}
                    </MenuItem>
                  ))}
                </TextField>
              )}
            {canManage && (
              <>
                <TextField
                  label={create ? "Describe the issue" : "Reply"}
                  multiline
                  minRows={4}
                  value={body}
                  onChange={(event) => setBody(event.target.value)}
                />
                {!create && !customer && (
                  <>
                    <FormControlLabel
                      control={
                        <Switch
                          checked={internal}
                          onChange={(event) =>
                            setInternal(event.target.checked)
                          }
                        />
                      }
                      label="Internal staff note"
                    />
                    <TextField
                      label="Change justification"
                      value={reason}
                      onChange={(event) => setReason(event.target.value)}
                    />
                  </>
                )}
              </>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button
            disabled={busy}
            onClick={() => {
              setCreate(false);
              setSelected(null);
            }}
          >
            Close
          </Button>
          {canManage && (
            <Button
              disabled={
                busy ||
                (create && (!subject || !body || (!customer && !tenant))) ||
                (!create &&
                  (customer ? !body && !rating : reason.trim().length < 8))
              }
              onClick={() => void save()}
            >
              Confirm {create ? "ticket" : "update"}
            </Button>
          )}
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
