"use client";
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  FormControlLabel,
  Stack,
  Switch,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
type Attachment = {
  id: string;
  filename: string;
  size_bytes: number;
  internal: boolean;
  available: boolean;
  retain_until: string;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformSupportAttachments({
  base,
  ticket,
  customer,
  canManage,
  closed,
}: {
  base: string;
  ticket: string;
  customer: boolean;
  canManage: boolean;
  closed: boolean;
}) {
  const [rows, setRows] = useState<Attachment[]>([]),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [reload, setReload] = useState(0),
    [internal, setInternal] = useState(false),
    [file, setFile] = useState<File | null>(null);
  const path = `${base}/${ticket}/attachments`;
  useEffect(() => {
    const controller = new AbortController();
    apiFetch(path, { cache: "no-store", signal: controller.signal })
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setRows(data.results);
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(cause.message);
      });
    return () => controller.abort();
  }, [path, reload]);
  async function upload() {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const data = new FormData();
      data.append("file", file);
      data.append("internal", String(!customer && internal));
      await read(await apiFetch(path, { method: "POST", body: data }));
      setFile(null);
      setReload((value) => value + 1);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function download(row: Attachment) {
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(`${path}/${row.id}`, {
        cache: "no-store",
      });
      if (!response.ok) {
        await read(response);
        return;
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = row.filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Stack spacing={1}>
      <Typography variant="h6">Private attachments</Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {rows.map((row) => (
        <Stack
          key={row.id}
          direction="row"
          spacing={1}
          sx={{ alignItems: "center" }}
        >
          <Typography>
            {row.filename} · {row.size_bytes} bytes
            {row.internal ? " · Internal staff evidence" : ""}
            {!row.available ? " · Retention payload removed" : ""}
          </Typography>
          <Button
            disabled={busy || !row.available}
            onClick={() => void download(row)}
          >
            Download attachment
          </Button>
        </Stack>
      ))}
      {!rows.length && <Typography>No attachments.</Typography>}
      {canManage && !closed && (
        <>
          <Typography variant="caption">
            PDF, PNG or JPEG up to 10 MB; ten retained files per ticket. Do not
            upload passwords or patient records. Uploads require a clean malware
            scan.
          </Typography>
          <input
            aria-label="Support attachment file"
            type="file"
            accept="application/pdf,image/png,image/jpeg"
            disabled={busy}
            onChange={(event) => setFile(event.target.files?.[0] || null)}
          />
          {!customer && (
            <FormControlLabel
              control={
                <Switch
                  checked={internal}
                  onChange={(_, value) => setInternal(value)}
                  disabled={busy}
                />
              }
              label="Internal staff attachment"
            />
          )}
          {file && <Typography>Selected: {file.name}</Typography>}
          <Button
            disabled={busy || !file || file.size > 10 * 1024 * 1024}
            onClick={() => void upload()}
          >
            Scan and upload attachment
          </Button>
        </>
      )}
    </Stack>
  );
}
