"use client";

import { useEffect, useState } from "react";
import { Alert, Button, MenuItem, Stack, TextField } from "@mui/material";
import { useLanguage } from "@/components/language-provider";
import { apiFetch, workspaceKey } from "@/lib/api";

const path = "/auth/privacy-requests";
const types = [
  ["ACCESS", "Access"],
  ["DELETION", "Deletion"],
  ["PORTABILITY", "Portability"],
  ["RECTIFICATION", "Correction"],
  ["RESTRICTION", "Restriction"],
  ["OBJECTION", "Objection"],
];
type PrivacyCase = { id: string; request_type: string; status: string };

async function read(response: Response) {
  const data = await response.json();
  if (!response.ok)
    throw new Error(
      data.detail || "The privacy request could not be processed.",
    );
  return data;
}

export function MyPrivacyRequests() {
  const { t } = useLanguage();
  const [workspace, setWorkspace] = useState("");
  const [type, setType] = useState("ACCESS");
  const [category, setCategory] = useState("profile");
  const [requestKey, setRequestKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{
    count: number;
    results: PrivacyCase[];
  }>();

  useEffect(() => {
    setWorkspace(workspaceKey() || "");
  }, []);
  useEffect(() => {
    if (!workspace) return;
    const controller = new AbortController();
    apiFetch(`${path}?page=${page}`, {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(read)
      .then((data) => {
        if (!controller.signal.aborted) setResult(data);
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [page, revision, workspace]);

  async function submit() {
    const key = requestKey || crypto.randomUUID();
    setRequestKey(key);
    setBusy(true);
    setError("");
    try {
      await read(
        await apiFetch(path, {
          method: "POST",
          body: JSON.stringify({
            request_key: key,
            request_type: type,
            data_categories: [category],
          }),
        }),
      );
      setRequestKey("");
      setPage(1);
      setRevision((value) => value + 1);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!workspace) return null;
  return (
    <Stack spacing={2}>
      <h3 className="font-semibold">{t("My privacy requests")}</h3>
      {error && <Alert severity="error">{error}</Alert>}
      <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
        <TextField
          select
          label={t("Request type")}
          value={type}
          onChange={(event) => {
            setType(event.target.value);
            setRequestKey("");
          }}
          disabled={busy}
        >
          {types.map(([value, label]) => (
            <MenuItem key={value} value={value}>
              {t(label)}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          select
          label={t("Data category")}
          value={category}
          onChange={(event) => {
            setCategory(event.target.value);
            setRequestKey("");
          }}
          disabled={busy}
        >
          {[
            ["profile", "Profile"],
            ["membership", "Membership"],
            ["consent", "Consent"],
            ["other", "Other"],
          ].map(([value, label]) => (
            <MenuItem key={value} value={value}>
              {t(label)}
            </MenuItem>
          ))}
        </TextField>
        <Button disabled={busy} onClick={() => void submit()}>
          {t("Submit privacy request for review")}
        </Button>
      </Stack>
      {result?.results.map((row) => (
        <p key={row.id}>
          {t(
            types.find(([value]) => value === row.request_type)?.[1] ||
              row.request_type,
          )}{" "}
          · {t(row.status.replaceAll("_", " "))} · {row.id}
        </p>
      ))}
      {result?.count === 0 && (
        <p>{t("No privacy requests in this workspace.")}</p>
      )}
      {result && result.count > 25 && (
        <Stack direction="row" spacing={1}>
          <Button
            disabled={page <= 1}
            onClick={() => setPage((value) => value - 1)}
          >
            {t("Previous")}
          </Button>
          <Button
            disabled={page * 25 >= result.count}
            onClick={() => setPage((value) => value + 1)}
          >
            {t("Next")}
          </Button>
        </Stack>
      )}
    </Stack>
  );
}
