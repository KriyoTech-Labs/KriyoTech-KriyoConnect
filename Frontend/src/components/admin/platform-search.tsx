"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Alert,
  List,
  ListItemButton,
  ListItemText,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";

type Result = { type: string; label: string; href: string };

export function PlatformSearch({
  query,
  onNavigate,
}: {
  query: string;
  onNavigate: () => void;
}) {
  const text = query.trim().slice(0, 100);
  const [response, setResponse] = useState<{
    query: string;
    rows?: Result[];
    error?: string;
  }>();

  useEffect(() => {
    if (text.length < 2) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await apiFetch(
          `/platform/search?q=${encodeURIComponent(text)}`,
          { signal: controller.signal, cache: "no-store" },
        );
        if (!res.ok)
          throw new Error("Could not search administration records.");
        const data = await res.json();
        if (!controller.signal.aborted)
          setResponse({ query: text, rows: data.results });
      } catch (error) {
        if (!controller.signal.aborted)
          setResponse({ query: text, error: (error as Error).message });
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [text]);

  if (text.length < 2 || response?.query !== text) return null;
  if (response.error) return <Alert severity="warning">{response.error}</Alert>;
  if (!response.rows?.length) return null;
  return (
    <>
      <Typography component="h3" variant="subtitle2" sx={{ px: 2 }}>
        Matching records
      </Typography>
      <List>
        {response.rows.map((row, index) => (
          <ListItemButton
            key={`${row.href}-${index}`}
            component={Link}
            href={row.href}
            onClick={onNavigate}
          >
            <ListItemText primary={row.label} secondary={row.type} />
          </ListItemButton>
        ))}
      </List>
    </>
  );
}
