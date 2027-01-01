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
  Paper,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
type Article = {
  id?: string;
  title: string;
  category: string;
  body: string;
  published: boolean;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformKnowledge({
  customer = false,
}: {
  customer?: boolean;
}) {
  const identity = usePlatformIdentity(),
    canRead = customer || !!identity?.capabilities.includes("support.read"),
    canManage =
      !customer && !!identity?.capabilities.includes("support.manage");
  const [rows, setRows] = useState<Article[]>([]),
    [count, setCount] = useState(0),
    [page, setPage] = useState(1),
    [query, setQuery] = useState(""),
    [search, setSearch] = useState(""),
    [revision, setRevision] = useState(0);
  const [article, setArticle] = useState<Article | null>(null),
    [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    setError("");
    apiFetch(
      `${customer ? "/support/articles" : "/platform/support-articles"}?${new URLSearchParams({ page: String(page), q: search })}`,
      { signal: controller.signal, cache: "no-store" },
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
  }, [customer, canRead, page, search, revision]);
  async function save() {
    if (!article) return;
    setBusy(true);
    setError("");
    try {
      const path = `/platform/support-articles${article.id ? `/${article.id}` : ""}`;
      await read(
        await apiFetch(path, {
          method: article.id ? "PUT" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...article, reason }),
        }),
      );
      setArticle(null);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">Support reading permission is required.</Alert>
    );
  return (
    <Stack spacing={2}>
      <Typography variant="h4">Support knowledge base</Typography>
      <Stack
        component="form"
        direction="row"
        spacing={2}
        onSubmit={(event) => {
          event.preventDefault();
          setPage(1);
          setSearch(query);
        }}
      >
        <TextField
          label="Search help articles"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <Button type="submit">Search help</Button>
      </Stack>
      {canManage && (
        <Button
          onClick={() => {
            setArticle({
              title: "",
              category: "GENERAL",
              body: "",
              published: false,
            });
            setReason("");
          }}
        >
          Create help article
        </Button>
      )}
      {error && !article && <Alert severity="error">{error}</Alert>}
      {rows.map((row) => (
        <Paper key={row.id} sx={{ p: 3 }}>
          <Typography variant="h6">{row.title}</Typography>
          <Typography variant="caption">
            {row.category}
            {!customer && (row.published ? " · Published" : " · Draft")}
          </Typography>
          <Typography sx={{ whiteSpace: "pre-wrap", mt: 2 }}>
            {row.body}
          </Typography>
          {canManage && (
            <Button
              onClick={() => {
                setArticle(row);
                setReason("");
              }}
            >
              Edit article
            </Button>
          )}
        </Paper>
      ))}
      {!rows.length && <Typography>No help articles found.</Typography>}
      <Stack direction="row">
        <Button
          disabled={page === 1}
          onClick={() => setPage((value) => value - 1)}
        >
          Previous help page
        </Button>
        <Button
          disabled={page * 25 >= count}
          onClick={() => setPage((value) => value + 1)}
        >
          Next help page
        </Button>
      </Stack>
      <Dialog
        open={!!article}
        onClose={() => {
          if (!busy) setArticle(null);
        }}
        fullWidth
      >
        <DialogTitle>Edit support article</DialogTitle>
        <DialogContent>
          {article && (
            <Stack spacing={2} sx={{ pt: 1 }}>
              <Alert severity="warning">
                Published articles are visible to all customer workspaces. Do
                not include customer records or credentials. Articles render as
                plain text.
              </Alert>
              {error && <Alert severity="error">{error}</Alert>}
              <TextField
                label="Article title"
                value={article.title}
                onChange={(event) =>
                  setArticle({ ...article, title: event.target.value })
                }
              />
              <TextField
                label="Article category"
                value={article.category}
                onChange={(event) =>
                  setArticle({ ...article, category: event.target.value })
                }
              />
              <TextField
                label="Article body"
                multiline
                minRows={8}
                value={article.body}
                onChange={(event) =>
                  setArticle({ ...article, body: event.target.value })
                }
              />
              <FormControlLabel
                label="Published for customers"
                control={
                  <Switch
                    checked={article.published}
                    onChange={(event) =>
                      setArticle({
                        ...article,
                        published: event.target.checked,
                      })
                    }
                  />
                }
              />
              <TextField
                label="Article change justification"
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setArticle(null)}>
            Close
          </Button>
          <Button
            disabled={
              busy ||
              reason.trim().length < 8 ||
              !article?.title ||
              !article?.body
            }
            onClick={() => void save()}
          >
            Confirm article change
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

export function PlatformSupportAnalytics() {
  const [data, setData] = useState<Record<string, unknown> | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    apiFetch("/platform/support-analytics", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(read)
      .then((result) => {
        if (!controller.signal.aborted) setData(result);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, []);
  return (
    <Stack spacing={2}>
      <Typography variant="h4">Support analytics</Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {data &&
        Object.entries(data)
          .filter(([key]) => key !== "by_status")
          .map(([key, value]) => (
            <Paper key={key} sx={{ p: 2 }}>
              <Typography>
                {key.replaceAll("_", " ")}:{" "}
                {value === null ? "No observations" : String(value)}
              </Typography>
            </Paper>
          ))}
    </Stack>
  );
}
